"""Load annotated cases and turn each one into a real DOCX file.

Text that a rule refers to carries a "key". "DOCUMENT" stands for a document-level violation.
"""
import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from docx import Document

from checker.extraction import ExtractedDocument

DOCUMENT = "DOCUMENT"


@dataclass(frozen=True)
class Rule:
    text: str
    violations: frozenset[str]


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    content: list[dict]
    rules: list[Rule]


def load_cases(path: Path) -> list[Case]:
    cases = []
    for raw in json.loads(path.read_text(encoding="utf-8"))["cases"]:
        rules = [Rule(r["text"], frozenset(r["violations"]))
                 for r in raw["rules"]]
        case = Case(raw["id"], raw["category"], raw["content"], rules)
        keys = [key for key, _ in expected_blocks(case) if key]
        if len(keys) != len(set(keys)):
            raise ValueError(f"{case.id}: keys must be unique")
        for rule in rules:
            unknown = rule.violations - set(keys) - {DOCUMENT}
            if unknown:
                raise ValueError(f"{case.id}: invalid annotation for rule {rule.text!r}")
        cases.append(case)
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Case ids must be unique")
    return cases


def _cell(cell) -> tuple[str | None, str]:
    return (None, cell) if isinstance(cell, str) else (cell.get("key"), cell["text"])


def expected_blocks(case: Case) -> list[tuple[str | None, str]]:
    """(key, text) of every block, in the order the extractor should return them."""
    parts = {"header": [], "body": [], "footer": []}
    for item in case.content:
        target = parts.get(item["type"], parts["body"])
        if item["type"] == "table":
            target += [_cell(cell) for row in item["rows"] for cell in row]
        elif item["type"] == "repeat":
            target += [(None, text) for text in item["texts"]] * item["times"]
        else:
            target.append((item.get("key"), item["text"]))
    return parts["header"] + parts["body"] + parts["footer"]


def build_docx(case: Case) -> bytes:
    doc = Document()
    section = doc.sections[0]
    for item in case.content:
        kind = item["type"]
        if kind == "heading":
            doc.add_heading(item["text"], level=1)
        elif kind == "paragraph":
            doc.add_paragraph(item["text"])
        elif kind == "repeat":
            for text in item["texts"] * item["times"]:
                doc.add_paragraph(text)
        elif kind in ("header", "footer"):
            getattr(section, kind).paragraphs[0].text = item["text"]
        elif kind == "table":
            table = doc.add_table(rows=len(item["rows"]), cols=len(item["rows"][0]), style="Table Grid")
            for table_row, row in zip(table.rows, item["rows"], strict=True):
                for table_cell, cell in zip(table_row.cells, row, strict=True):
                    table_cell.text = _cell(cell)[1]
        else:
            raise ValueError(f"{case.id}: unknown content type {kind!r}")
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def locations_to_units(case: Case, document: ExtractedDocument) -> dict[str, str]:
    """Map each extracted location to its key, or to the location itself if it has none.

    Fails if extraction lost, added or reordered text, so parser errors cannot pass as model errors.
    """
    expected = expected_blocks(case)
    if [block.text for block in document.blocks] != [text for _, text in expected]:
        raise ValueError(f"{case.id}: extracted text differs from the case definition")
    units = {block.location: key or block.location
             for block, (key, _) in zip(document.blocks, expected, strict=True)}
    if len(units) != len(expected):
        raise ValueError(f"{case.id}: block locations are not unique")
    return units
