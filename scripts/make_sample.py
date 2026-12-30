"""Create the synthetic sample document. All content is invented."""
from pathlib import Path

from docx import Document

PATH = Path(__file__).resolve().parent.parent / "samples" / "synthetic_system.docx"


def build():
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Synthetic example document"
    doc.sections[0].footer.paragraphs[0].text = "For software testing only"
    doc.add_heading("System Overview", level=1)
    doc.add_paragraph("The system monitors a wide area and reports to the operator.")
    doc.add_paragraph("The maximum detection range is 50 km.")
    doc.add_heading("Installation", level=1)
    doc.add_paragraph("Installation steps are described in Section 50 of the installation manual.")
    table = doc.add_table(rows=2, cols=2, style="Table Grid")
    for cell, text in zip((c for row in table.rows for c in row.cells),
                          ("Topic", "Description", "Coverage", "The maximum detection range is 50 km.")):
        cell.text = text
    doc.add_paragraph("Contact the support team with any questions.")
    return doc


if __name__ == "__main__":
    PATH.parent.mkdir(exist_ok=True)
    build().save(PATH)
    print(PATH)
