from io import BytesIO

import pytest
from docx import Document
from docx.oxml import OxmlElement

from checker.extraction import ExtractionError, extract_docx
from scripts.make_sample import build


def to_bytes(document) -> bytes:
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_sample_blocks_are_in_document_order_with_locations():
    result = extract_docx(to_bytes(build()))
    assert [b.id for b in result.blocks] == [f"B{n}" for n in range(1, len(result.blocks) + 1)]
    ranges = [b.location for b in result.blocks if "50 km" in b.text]
    assert ranges == ['Paragraph 3 (under "System Overview")', "Table 1, row 2, column 2"]
    assert result.blocks[0].location == "Section 1 header, Paragraph 1"
    assert result.blocks[-1].location == "Section 1 footer, Paragraph 1"
    assert result.blocks[-2].text.startswith("Contact")  # the paragraph after the table stays after it
    assert result.warnings == []


def test_merged_cells_appear_once_and_nested_tables_are_read():
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "merged"
    table.cell(1, 1).add_table(rows=1, cols=1).cell(0, 0).text = "nested"
    result = extract_docx(to_bytes(doc))
    assert [(b.text, b.location) for b in result.blocks] == [
        ("merged", "Table 1, row 1, column 1"),
        ("nested", "Table 1, row 2, column 2, nested table 1, row 1, column 1")]


@pytest.mark.parametrize("tag, expected", [
    ("w:ins", "tracked changes"), ("w:footnoteReference", "footnotes"),
    ("w:txbxContent", "text boxes"), ("a:blip", "images"), ("w:sdt", "content controls"),
    ("w:altChunk", "embedded objects")])
def test_unsupported_content_is_reported(tag, expected):
    doc = Document()
    doc.add_paragraph("text").runs[0]._r.append(OxmlElement(tag))
    warnings = extract_docx(to_bytes(doc)).warnings
    assert len(warnings) == 1 and expected in warnings[0]


@pytest.mark.parametrize("data", [b"", b"not a docx", to_bytes(Document())])
def test_unreadable_or_empty_documents_are_rejected(data):
    with pytest.raises(ExtractionError):
        extract_docx(data)


@pytest.mark.parametrize("wrapper, expected", [
    ("w:customXml", "custom XML"), ("w:smartTag", "other unsupported"), ("w:fldSimple", "other unsupported")])
def test_text_omitted_because_of_its_wrapper_is_reported(wrapper, expected):
    doc = Document()
    doc.add_paragraph("Normal text.")
    hidden = doc.add_paragraph("The maximum detection range is 50 km.")
    element = OxmlElement(wrapper)
    if wrapper == "w:customXml":  # around the whole paragraph, as in the review
        hidden._p.addprevious(element)
        element.append(hidden._p)
    else:
        hidden._p.append(element)
        element.append(hidden.runs[0]._r)
    result = extract_docx(to_bytes(doc))
    assert [b.text for b in result.blocks] == ["Normal text."]
    assert len(result.warnings) == 1 and expected in result.warnings[0]


def test_hyperlink_text_is_read_without_a_warning():
    doc = Document()
    paragraph = doc.add_paragraph("See ")
    link = OxmlElement("w:hyperlink")
    link.append(paragraph.add_run("the guide")._r)
    paragraph._p.append(link)
    result = extract_docx(to_bytes(doc))
    assert (result.blocks[0].text, result.warnings) == ("See the guide", [])


def test_oversized_uncompressed_document_is_rejected(monkeypatch):
    monkeypatch.setattr("checker.extraction.MAX_UNCOMPRESSED_BYTES", 1000)
    with pytest.raises(ExtractionError, match="too large"):
        extract_docx(to_bytes(build()))
