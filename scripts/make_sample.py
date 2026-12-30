"""Create the synthetic example documents in samples/. All content is invented."""
from pathlib import Path

from docx import Document

FOLDER = Path(__file__).resolve().parent.parent / "samples"
PATH = FOLDER / "synthetic_system.docx"


def _new_document():
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Synthetic example document"
    doc.sections[0].footer.paragraphs[0].text = "For software testing only"
    return doc


def _add_table(doc, *rows):
    table = doc.add_table(rows=len(rows), cols=len(rows[0]), style="Table Grid")
    for table_row, row in zip(table.rows, rows, strict=True):
        for cell, text in zip(table_row.cells, row, strict=True):
            cell.text = text


def build():
    doc = _new_document()
    doc.add_heading("System Overview", level=1)
    doc.add_paragraph("The system monitors a wide area and reports to the operator.")
    doc.add_paragraph("The maximum detection range is 50 km.")
    doc.add_heading("Installation", level=1)
    doc.add_paragraph("Installation steps are described in Section 50 of the installation manual.")
    _add_table(doc, ("Topic", "Description"), ("Coverage", "The maximum detection range is 50 km."))
    doc.add_paragraph("Contact the support team with any questions.")
    return doc


def build_status_report():
    doc = _new_document()
    doc.add_heading("Monthly Status Report", level=1)
    doc.add_paragraph("Work on the operator console continued as planned.")
    doc.add_paragraph("The user interface review was led by Robin Sample.")
    _add_table(doc, ("Topic", "Contact"), ("Training", "training@example.com"), ("Repairs", "Ask at the service desk"))
    doc.add_paragraph("The next report will cover the documentation update.")
    return doc


def build_visitor_guide():
    doc = _new_document()
    doc.add_heading("Visitor Guide", level=1)
    doc.add_paragraph("Please sign in at the reception desk when you arrive.")
    doc.add_paragraph("Tours start every day at 10:00 and end in Hall 3.")
    doc.add_paragraph("Photography is allowed in the garden.")
    return doc


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for name, builder in (("synthetic_system", build), ("synthetic_status_report", build_status_report),
                          ("synthetic_visitor_guide", build_visitor_guide)):
        path = FOLDER / f"{name}.docx"
        if not path.exists():  # saving again would change the file without changing its content
            builder().save(path)
            print(path)
