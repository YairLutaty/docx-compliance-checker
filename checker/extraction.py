"""DOCX -> ordered text blocks with stable IDs and human-readable locations."""
from dataclasses import dataclass, field
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table


MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # a small DOCX can expand enormously


class ExtractionError(Exception):
    """The file cannot be read, or holds no text that can be examined."""


@dataclass(frozen=True)
class Block:
    id: str
    location: str
    text: str


@dataclass
class ExtractedDocument:
    blocks: list[Block] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# Content this parser does not read. Each kind found is reported to the user.
UNSUPPORTED = {
    "images": ("a:blip", "v:imagedata"),
    "text boxes": ("w:txbxContent",),
    "charts or diagrams": ("c:chart", "dgm:relIds"),
    "footnotes": ("w:footnoteReference",),
    "endnotes": ("w:endnoteReference",),
    "comments": ("w:commentReference",),
    "tracked changes (inserted or moved text is not examined)": (
        "w:ins", "w:del", "w:moveFrom", "w:moveTo"),
    "content controls (such as form fields or a generated table of contents)": ("w:sdt",),
    "equations": ("m:oMath",),
    "embedded objects": ("w:object", "w:altChunk"),
    "custom XML sections": ("w:customXml",),
}
# Text is read only through these elements. Text inside anything else is reported as not examined.
READ_THROUGH = ("w:p", "w:r", "w:hyperlink", "w:tbl", "w:tr", "w:tc", "w:body", "w:hdr", "w:ftr", "w:document")
EXTRA_NAMESPACES = {
    "v": "urn:schemas-microsoft-com:vml",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}


def extract_docx(data: bytes) -> ExtractedDocument:
    try:
        with ZipFile(BytesIO(data)) as archive:
            size = sum(entry.file_size for entry in archive.infolist())
    except (BadZipFile, ValueError, OSError):
        raise ExtractionError("This file is not a valid DOCX document.") from None
    if size > MAX_UNCOMPRESSED_BYTES:
        raise ExtractionError("This document is too large when uncompressed.")
    try:
        document = Document(BytesIO(data))
        result = _extract(document)
    except Exception as error:  # python-docx raises many types for malformed files
        raise ExtractionError(f"Could not read this file as a DOCX document ({type(error).__name__}).") from error
    if not result.blocks:
        raise ExtractionError("No supported text was found in this document. " + " ".join(result.warnings))
    return result


def _extract(document) -> ExtractedDocument:
    result = ExtractedDocument()
    headers, footers = _headers_and_footers(document)
    for name, part in headers:
        _add_container(result, part, name)
    _add_container(result, document, "")
    for name, part in footers:
        _add_container(result, part, name)

    roots = [document.element.body] + [part._element for _, part in headers + footers]
    known = {_tag(tag) for tags in UNSUPPORTED.values() for tag in tags}
    for label, tags in UNSUPPORTED.items():
        if any(next(root.iter(_tag(tag)), None) is not None for root in roots for tag in tags):
            result.warnings.append(f"Not examined: {label}.")
    if any(_is_unread(text, known) for root in roots for text in root.iter(qn("w:t"))):
        result.warnings.append("Not examined: text inside other unsupported structures (such as fields).")
    return result


def _tag(name: str) -> str:
    prefix, local = name.split(":")
    if prefix in EXTRA_NAMESPACES:
        return f"{{{EXTRA_NAMESPACES[prefix]}}}{local}"
    return qn(name)


def _is_unread(text, known: set[str]) -> bool:
    """True if the text sits inside a structure that is neither read nor already reported."""
    ancestors = {ancestor.tag for ancestor in text.iterancestors()}
    return not ancestors & known and bool(ancestors - {qn(tag) for tag in READ_THROUGH})


def _headers_and_footers(document):
    headers, footers = [], []
    for number, section in enumerate(document.sections, 1):
        for kind, target in (("header", headers), ("footer", footers)):
            for prefix, label in (("", ""), ("first_page_", "first-page "), ("even_page_", "even-page ")):
                part = getattr(section, prefix + kind)
                if not part.is_linked_to_previous:  # linked parts only repeat an earlier section
                    target.append((f"Section {number} {label}{kind}", part))
    return headers, footers


def _add_container(result: ExtractedDocument, container, prefix: str) -> None:
    """Add a container's paragraphs and tables in document order. Empty paragraphs are not counted."""
    paragraph_number = table_number = 0
    heading = ""
    for item in container.iter_inner_content():
        if isinstance(item, Table):
            table_number += 1
            _add_table(result, item, _join(prefix, f"Table {table_number}"))
        elif item.text.strip():
            paragraph_number += 1
            text = item.text.strip()
            location = _join(prefix, f"Paragraph {paragraph_number}")
            if ((item.style.name if item.style else "") or "").startswith(("Heading", "Title")):
                heading = text
            elif heading:
                location += f' (under "{heading[:60]}")'
            _add_block(result, location, text)


def _add_table(result: ExtractedDocument, table: Table, prefix: str) -> None:
    seen = []  # merged cells are returned once per grid position they span
    for row_number, row in enumerate(table.rows, 1):
        for column_number, cell in enumerate(row.cells, row.grid_cols_before + 1):
            if any(cell._tc is tc for tc in seen):
                continue
            seen.append(cell._tc)
            location = f"{prefix}, row {row_number}, column {column_number}"
            nested = 0
            for item in cell.iter_inner_content():
                if isinstance(item, Table):
                    nested += 1
                    _add_table(result, item, f"{location}, nested table {nested}")
                elif item.text.strip():
                    _add_block(result, location, item.text.strip())


def _add_block(result: ExtractedDocument, location: str, text: str) -> None:
    result.blocks.append(Block(f"B{len(result.blocks) + 1}", location, text))


def _join(prefix: str, name: str) -> str:
    return f"{prefix}, {name}" if prefix else name
