"""Checks the benchmark itself, with a scripted model. It says nothing about real model accuracy."""
import json
from pathlib import Path

import pytest

from checker.analysis import Evidence, Finding, RuleResult, Status
from checker.extraction import extract_docx
from checker.llm import LLMError
from evaluation.cases import DOCUMENT, Rule, build_docx, load_cases, locations_to_units
from evaluation.metrics import score_rule, summarize
from evaluation.run import run_cases

CASES = load_cases(Path(__file__).parent.parent / "evaluation" / "dev_cases.json")
UNITS = {"Paragraph 1": "a", "Paragraph 2": "b", "Paragraph 3": "Paragraph 3"}


def rule(*violations):
    return Rule("rule", frozenset(violations))


def result(*locations, evidence=Evidence.VERIFIED, status=Status.VIOLATIONS):
    return RuleResult("rule", status, [Finding(evidence, place, "q", "why") for place in locations])


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_every_case_survives_the_docx_round_trip(case):
    locations_to_units(case, extract_docx(build_docx(case)))


def test_counts_and_ratios():
    found = score_rule(rule("a", "b"), result("Paragraph 1", "Paragraph 1", "Paragraph 3"), UNITS)
    assert (found.true_positives, found.false_positives, found.false_negatives, found.duplicates) == (
        ["a"], ["Paragraph 3"], ["b"], 1)
    summary = summarize([found])
    assert (summary["semantic_precision"], summary["semantic_recall"], summary["semantic_f1"]) == (0.5, 0.5, 0.5)


def test_finding_on_a_table_label_is_a_false_positive():
    case = next(c for c in CASES if c.id == "table")
    units = locations_to_units(case, extract_docx(build_docx(case)))
    score = score_rule(case.rules[0], result("Table 1, row 2, column 1"), units)
    assert score.false_positives == ["Table 1, row 2, column 1"]
    assert score.false_negatives == ["accuracy", "speed"]


def test_unverified_quote_still_counts_as_detection_but_not_as_grounded():
    score = score_rule(rule("a"), result("Paragraph 1", evidence=Evidence.UNVERIFIED), UNITS)
    assert score.true_positives == ["a"]
    summary = summarize([score])
    assert (summary["semantic_recall"], summary["evidence_grounding"]) == (1, 0)
    assert (summary["grounded_true_positives"], summary["grounded_recall"]) == (0, 0)


def test_only_verified_findings_in_expected_blocks_are_grounded_true_positives():
    findings = (result("Paragraph 1").findings  # verified, expected
                + result("Paragraph 2", evidence=Evidence.UNVERIFIED).findings  # expected, not verified
                + result("Paragraph 3").findings)  # verified, not expected
    summary = summarize([score_rule(rule("a", "b"), RuleResult("rule", Status.VIOLATIONS, findings), UNITS)])
    assert (summary["semantic_true_positives"], summary["grounded_true_positives"]) == (2, 1)
    assert (summary["semantic_recall"], summary["grounded_recall"]) == (1, 0.5)


def test_document_level_finding():
    found = result("Whole document", evidence=Evidence.DOCUMENT_LEVEL)
    assert score_rule(rule(DOCUMENT), found, UNITS).true_positives == [DOCUMENT]
    assert score_rule(rule(), found, UNITS).false_positives == [DOCUMENT]
    assert score_rule(rule("a"), found, UNITS).false_negatives == ["a"]
    assert score_rule(rule(DOCUMENT), result("Paragraph 1"), UNITS).false_negatives == [DOCUMENT]


def test_unchecked_rules_lower_recall_completion_and_clean_accuracy():
    unchecked = result(status=Status.NOT_CHECKED)
    summary = summarize([score_rule(rule("a"), unchecked, UNITS), score_rule(rule(), unchecked, UNITS)])
    assert (summary["semantic_recall"], summary["rule_completion"], summary["clean_rule_accuracy"]) == (0, 0, 0)
    assert summary["semantic_precision"] is None and summary["evidence_grounding"] is None


class Oracle:
    """Answers from the annotations, to prove that a perfect checker scores 1.0."""

    def complete(self, system, user, schema):
        rule_text, document = user.removeprefix("RULE:\n").split("\n\nDOCUMENT:\n")
        blocks = [json.loads(line) for line in document.splitlines()]
        for case in CASES:
            document = extract_docx(build_docx(case))
            if [b["text"] for b in blocks] == [b.text for b in document.blocks]:
                units = locations_to_units(case, document)
                wanted = next(r for r in case.rules if r.text == rule_text).violations
        findings = [{"kind": "quoted", "block_id": b["id"], "quote": b["text"], "explanation": ""}
                    for b in blocks if units[b["location"]] in wanted]
        if DOCUMENT in wanted:
            findings.append({"kind": "document_level", "block_id": "", "quote": "", "explanation": ""})
        return json.dumps({"findings": findings})


class Offline:
    def complete(self, system, user, schema):
        raise LLMError("offline")


def test_perfect_and_failed_runs_score_as_expected():
    perfect = run_cases(CASES, Oracle(), 60_000)["summary"]
    for metric in ("semantic_precision", "semantic_recall", "semantic_f1", "grounded_recall", "evidence_grounding", "rule_completion", "clean_rule_accuracy"):
        assert perfect[metric] == 1
    failed = run_cases(CASES, Offline(), 60_000)["summary"]
    assert failed["semantic_recall"] == failed["rule_completion"] == failed["clean_rule_accuracy"] == 0
