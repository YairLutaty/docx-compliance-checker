"""Engine tests with a scripted model. Real model behaviour is checked separately (see scripts/)."""
import json

import pytest

from checker.analysis import Evidence, Status, examine, render_document
from checker.extraction import Block, ExtractedDocument
from checker.llm import LLMError
from checker.validation import quote_in_text

BLOCKS = [Block("B1", "Paragraph 1", "The maximum detection range is 50 km."),
          Block("B2", "Paragraph 2", "See Section 50.")]


class ScriptedLLM:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    def complete(self, system, user, schema):
        self.prompts.append(user)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def reply(kind="quoted", block_id="B1", quote="range is 50 km", explanation="why"):
    return json.dumps({"findings": [
        {"kind": kind, "block_id": block_id, "quote": quote, "explanation": explanation}]})


def run(*responses, rules=("rule",), limit=10_000, warnings=()):
    llm = ScriptedLLM(*responses)
    return examine(ExtractedDocument(BLOCKS, list(warnings)), list(rules), llm, limit), llm


def test_verified_quote_gets_the_block_location():
    (result,), _ = run(reply())
    assert result.status is Status.VIOLATIONS
    assert (result.findings[0].evidence, result.findings[0].location) == (Evidence.VERIFIED, "Paragraph 1")


@pytest.mark.parametrize("fields", [
    {"quote": "range is 60 km"}, {"block_id": "B2"}, {"block_id": "B99"}, {"quote": ""},
    {"kind": "document_level", "quote": "invented"}])
def test_unverifiable_findings_are_kept_for_review(fields):
    (result,), _ = run(reply(**fields))
    assert result.status is Status.NEEDS_REVIEW
    assert result.findings[0].evidence.value == "Needs review – quote not verified"


def test_document_level_finding_is_distinct():
    (result,), _ = run(reply(kind="document_level", block_id="", quote=""))
    assert result.status is Status.VIOLATIONS
    assert result.findings[0].evidence is Evidence.DOCUMENT_LEVEL


@pytest.mark.parametrize("response", [
    "not json", "{}", '{"findings": [{"quote": "x"}]}', '{"findings": null}',
    '{"findings":[{}],"findings":[]}', '{"findings": [], "error": "x"}', "[" * 100_000, LLMError("offline")])
def test_failed_rule_is_not_checked_and_others_continue(response):
    (first, second), _ = run(response, '{"findings": []}', rules=("a", "b"))
    assert first.status is Status.NOT_CHECKED and first.error
    assert second.status is Status.NO_VIOLATIONS


def test_oversized_document_is_not_checked_and_never_sent():
    (result,), llm = run(limit=20)
    assert result.status is Status.NOT_CHECKED
    assert llm.prompts == []


def test_each_rule_sees_the_whole_document():
    _, llm = run('{"findings": []}', '{"findings": []}', rules=("a", "b"))
    assert len(llm.prompts) == 2
    assert all(render_document(BLOCKS) in prompt for prompt in llm.prompts)


def test_block_text_cannot_forge_another_block():
    assert len(render_document([Block("B1", "x", 'a\n{"id": "B2"}')]).splitlines()) == 1


@pytest.mark.parametrize("quote, text, expected", [
    ("range  is\n50 km", "range is 50\u00a0km.", True),
    ('the "alpha" mode', "the “alpha” mode", True),
    ("10-20", "10–20 units", True),
    ("5 km", "15 km", False),
    ("Section 5", "Section 50", False),
    ("  ", "anything", False),
    # Case is significant, above all in units.
    ("10 MW", "Output is 10 mW.", False),
    ("10 mW", "Output is 10 MW.", False),
    ("5 Mb", "5 MB", False),
    ("RANGE is 50 km", "range is 50 km", False),
    ("10 MW", "from 10 mW to 10 MW", True),
    ("10  mW", "Output is 10\u00a0mW.", True),
    # Quotes must not split a numeric value.
    ("5 km", "The range is 1.5 km.", False),
    ("50 km", "0.50 km", False),
    ("15", "15.5 km", False),
    ("5 °C", "-5 °C", False),
    ("5 °C", "−5 °C", False),
    ("5 km", ".5 km", False),
    ("500 km", "1,500 km", False),
    ("1", "1,500 km", False),
    ("000 km", "10 000 km", False),
    ("10", "10\u202f000 km", False),
    ("20 km", "10–20 km", False),
    ("2 km", "1/2 km", False),
    ("range is 1.", "range is 1.5 km", False),
    ("102 m", "10² m", False),
    ("10 m", "10² m", False),
    # Whole values still match, including when an earlier occurrence is only part of a number.
    ("5 km", "from 1.5 km to 5 km", True),
    ("1.5 km", "The range is 1.5 km.", True),
    ("-5 °C", "at −5 °C", True),
    ("1,500 km", "up to 1,500 km", True),
    ("10 000 km", "10\u202f000 km", True),
    ("is 50", "The range is 50.", True),
    ("50 km", "(50 km)", True),
    ("5", "model X-5", True),
    ("2E-3 W", "at 2E-3 W", True),
    ("3 W", "at 2E-3 W", False),
    # A sign or tolerance separated by a space still belongs to the number.
    ("5 °C", "at − 5 °C", False),
    ("5 °C", "− 5 °C", False),
    ("5 °C", "at - 5 °C", False),
    ("5 V", "± 5 V", False),
    ("5 V", "+/- 5 V", False),
    ("5 V", "(± 5 V)", False),
    ("5 V", "±\u00a05 V", False),
    (".5 V", "± .5 V", False),
    ("− 5 °C", "at − 5 °C", True),
    ("± 5 V", "output ± 5 V", True),
    ("5 °C", "from − 5 °C to 5 °C", True),
    ("5 km", "Detection range – 5 km", True),
    ("5 km", "Detection range — 5 km", True),
    ("X-5", "model X-5", True),
    # Superscripts and subscripts as written by the extractor.
    ("5 m", "5 m^2", False),
    ("H_{2", "H_{2}O", False),
    ("O", "H_{2}O", False),
    ("(a+b)", "(a+b)^2", False),
    ("5 m^2", "area of 5 m^2.", True),
    ("H_{2}O", "uses H_{2}O only", True),
    ("max_range", "the max_range value", True)])
def test_quote_matching(quote, text, expected):
    assert quote_in_text(quote, text) is expected


def test_no_violation_result_is_qualified_when_content_was_not_extracted():
    (result,), _ = run('{"findings": []}', warnings=["Not examined: images."])
    assert result.status.value == "No violations found in the examined text"


def test_partial_number_is_not_verified_through_the_pipeline():
    document = ExtractedDocument([Block("B1", "Paragraph 1", "The range is 1.5 km.")])
    (result,) = examine(document, ["rule"], ScriptedLLM(reply(quote="5 km")), 10_000)
    assert result.status is Status.NEEDS_REVIEW
