"""Run the real checker on annotated cases and score it.

    python -m evaluation.run evaluation/dev_cases.json --output results.json
    python -m evaluation.run evaluation/dev_cases.json --write-docx DIR    (no LLM; only writes the files)
"""
import argparse
import hashlib
import json
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from checker.analysis import Completer, examine
from checker.extraction import extract_docx
from checker.llm import LLMClient, Settings

from .cases import Case, build_docx, load_cases, locations_to_units
from .metrics import score_rule, summarize


def run_cases(cases: list[Case], llm: Completer, max_document_chars: int) -> dict:
    scores, by_category, details = [], {}, []
    for case in cases:
        document = extract_docx(build_docx(case))
        units = locations_to_units(case, document)
        results = examine(document, [rule.text for rule in case.rules], llm, max_document_chars)
        for rule, result in zip(case.rules, results, strict=True):
            score = score_rule(rule, result, units)
            scores.append(score)
            by_category.setdefault(case.category, []).append(score)
            details.append({"case": case.id, "rule": rule.text, "status": result.status.value,
                            "error": result.error, "seconds": round(result.seconds, 1),
                            "score": asdict(score), "findings": [asdict(f) for f in result.findings]})
            print(f"{case.id}: {rule.text}\n    {result.status.value} ({result.seconds:.1f}s) "
                  f"TP={score.true_positives} FP={score.false_positives} FN={score.false_negatives}", flush=True)
    return {"summary": summarize(scores),
            "by_category": {name: summarize(group) for name, group in by_category.items()},
            "details": details}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--output", type=Path, help="where to save the full results as JSON")
    parser.add_argument("--write-docx", type=Path, metavar="DIR", help="write the DOCX files and stop")
    args = parser.parse_args()
    cases = load_cases(args.cases)
    if args.write_docx:
        args.write_docx.mkdir(parents=True, exist_ok=True)
        for case in cases:
            (args.write_docx / f"{case.id}.docx").write_bytes(build_docx(case))
        return
    settings = Settings.from_env()
    report = {
        "run": {
            "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cases_file": args.cases.name,
            "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
            "commit": _git("rev-parse", "HEAD"),
            "uncommitted_checker_changes": bool(_git("status", "--short", "--", "checker")),
            "model": settings.model,
            "reasoning_effort": settings.reasoning_effort,
            "max_output_tokens": settings.max_output_tokens,
        },
        **run_cases(cases, LLMClient(settings), settings.max_document_chars),
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
