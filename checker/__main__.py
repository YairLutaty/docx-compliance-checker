"""Command line for the checker: python -m checker report.docx --rule "Do not name any supplier." """
import argparse
import json
import sys
from pathlib import Path

from .analysis import Evidence, RuleResult, Status, examine
from .extraction import ExtractionError, extract_docx
from .llm import LLMClient, Settings

EXIT_CODES = """\
exit codes: 0 every rule was checked (with or without violations)
            1 at least one rule was not checked
            2 nothing was examined (invalid arguments, settings or document)"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check", description="Examine a DOCX document against rules written in English.",
        epilog=EXIT_CODES, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("document", type=Path, help="DOCX file")
    parser.add_argument("--rule", action="append", default=[], help="one rule; repeat for more")
    parser.add_argument("--rules-file", type=Path, help="UTF-8 text file with one rule per line")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    try:
        lines = args.rules_file.read_text(encoding="utf-8-sig").splitlines() if args.rules_file else []
        data = args.document.read_bytes()
    except (OSError, UnicodeDecodeError) as error:
        parser.error(f"could not read a file: {getattr(error, 'strerror', None) or 'it is not UTF-8 text'}")
    rules = [rule.strip() for rule in args.rule + lines if rule.strip()]
    if not rules:
        parser.error("give at least one rule with --rule or --rules-file")
    try:
        settings = Settings.from_env()
    except ValueError:
        parser.error("an LLM_ or MAX_DOCUMENT_CHARS environment variable is not a valid number")
    try:
        document = extract_docx(data)
    except ExtractionError as error:
        parser.error(str(error))

    results = examine(
        document, rules, LLMClient(settings), settings.max_document_chars,
        on_rule_start=lambda i, _: print(f"Examining rule {i + 1} of {len(rules)}...", file=sys.stderr, flush=True))
    if args.json:
        print(json.dumps({
            "document": args.document.name,
            "model": settings.model,
            "coverage_warnings": document.warnings,
            "results": [_as_dict(result) for result in results],
        }, indent=2, ensure_ascii=False))
    else:
        print(_as_text(args.document.name, document.warnings, results))
    return 1 if any(result.status is Status.NOT_CHECKED for result in results) else 0


def _as_dict(result: RuleResult) -> dict:
    return {
        "rule": result.rule,
        "status": result.status.value,
        "error": result.error,
        "seconds": round(result.seconds, 1),
        "findings": [{"location": f.location, "quote": f.quote, "explanation": f.explanation,
                      "evidence": f.evidence.value} for f in result.findings],
    }


def _as_text(name: str, warnings: list[str], results: list[RuleResult]) -> str:
    lines = [f"Document: {name}", *(f"Warning: {warning}" for warning in warnings)]
    for number, result in enumerate(results, 1):
        lines += ["", f"Rule {number}: {result.rule}", f"Status: {result.status.value}"]
        if result.error:
            lines.append(f"Reason: {result.error}")
        for finding in result.findings:
            lines.append(f"- Location: {finding.location}")
            if finding.evidence is not Evidence.DOCUMENT_LEVEL:
                lines.append(f"  Quote: {finding.quote}")
            lines += [f"  Why: {finding.explanation}", f"  Evidence: {finding.evidence.value}"]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
