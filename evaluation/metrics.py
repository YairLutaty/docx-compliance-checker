"""Violation-level metrics. See evaluation/README.md for the definitions."""
from dataclasses import dataclass, field

from checker.analysis import Evidence, RuleResult, Status

from .cases import DOCUMENT, Rule


@dataclass(frozen=True)
class RuleScore:
    """Counts for one rule examined in one document. A unit is one block, or the whole document."""
    completed: bool
    true_positives: list[str] = field(default_factory=list)
    false_positives: list[str] = field(default_factory=list)
    false_negatives: list[str] = field(default_factory=list)
    duplicates: int = 0
    expected_quoted: int = 0
    grounded_true_positives: list[str] = field(default_factory=list)
    quoted_findings: int = 0
    grounded_findings: int = 0
    expected_clean: bool = False


def score_rule(rule: Rule, result: RuleResult, units: dict[str, str]) -> RuleScore:
    cited = [DOCUMENT if f.evidence is Evidence.DOCUMENT_LEVEL else units.get(f.location, f.location)
             for f in result.findings]
    predicted = set(cited)
    verified = {unit for unit, f in zip(cited, result.findings) if f.evidence is Evidence.VERIFIED}
    quoted = [f for f in result.findings if f.evidence is not Evidence.DOCUMENT_LEVEL]
    return RuleScore(
        completed=result.status is not Status.NOT_CHECKED,
        true_positives=sorted(predicted & rule.violations),
        false_positives=sorted(predicted - rule.violations),
        false_negatives=sorted(rule.violations - predicted),  # includes rules that were not checked
        duplicates=len(cited) - len(set(cited)),
        expected_quoted=len(rule.violations - {DOCUMENT}),
        grounded_true_positives=sorted(verified & rule.violations),
        quoted_findings=len(quoted),
        grounded_findings=sum(f.evidence is Evidence.VERIFIED for f in quoted),
        expected_clean=not rule.violations,
    )


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarize(scores: list[RuleScore]) -> dict:
    """Micro-average: counts are pooled over all rules. None means the metric is undefined.

    "semantic_" metrics count findings in the right place whether or not the quote was verified.
    "grounded_" metrics count only those with a verified quote.
    """
    tp = sum(len(s.true_positives) for s in scores)
    fp = sum(len(s.false_positives) for s in scores)
    fn = sum(len(s.false_negatives) for s in scores)
    grounded_tp = sum(len(s.grounded_true_positives) for s in scores)
    clean = [s for s in scores if s.expected_clean]
    return {
        "rule_checks": len(scores),
        "semantic_true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "semantic_precision": _ratio(tp, tp + fp),
        "semantic_recall": _ratio(tp, tp + fn),
        "semantic_f1": _ratio(2 * tp, 2 * tp + fp + fn),
        "grounded_true_positives": grounded_tp,
        "grounded_recall": _ratio(grounded_tp, sum(s.expected_quoted for s in scores)),
        "evidence_grounding": _ratio(sum(s.grounded_findings for s in scores),
                                     sum(s.quoted_findings for s in scores)),
        "rule_completion": _ratio(sum(s.completed for s in scores), len(scores)),
        "clean_rule_accuracy": _ratio(sum(s.completed and not s.false_positives for s in clean), len(clean)),
        "duplicate_findings": sum(s.duplicates for s in scores),
    }
