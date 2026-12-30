"""Streamlit interface. All examination logic lives in the `checker` package.

Document and model text is shown with st.text, never as Markdown: it is untrusted, and Markdown
could make the browser load remote images.
"""
import hashlib
from pathlib import Path

import streamlit as st

from checker.analysis import Evidence, Status, examine
from checker.extraction import ExtractionError, extract_docx
from checker.llm import LLMClient, Settings

DEFAULT_RULES = "Do not disclose numerical system performance information."

UPLOAD, EXAMPLE = "Upload my own DOCX", "Try a synthetic example"
SAMPLES = Path(__file__).parent / "samples"
EXAMPLES = {  # name: (file, suggested rules)
    "Product description": ("synthetic_system.docx", DEFAULT_RULES),
    "Status report, with several rules": (
        "synthetic_status_report.docx",
        "Do not mention any person by name.\n"
        "Do not include email addresses or phone numbers.\n"
        "Do not disclose numerical system performance information."),
    "Visitor guide, with nothing to report": (
        "synthetic_visitor_guide.docx",
        "Do not disclose numerical system performance information.\nDo not mention any person by name."),
}

st.set_page_config(page_title="Document compliance checker")
settings = Settings.from_env()

st.title("Document compliance checker")
st.caption(f"Model: {settings.model} on {settings.server_name}")

source = st.radio("Document", [UPLOAD, EXAMPLE], horizontal=True)
name = data = None
if source == UPLOAD:
    source_id, suggested_rules = UPLOAD, DEFAULT_RULES
    upload = st.file_uploader("Your document (DOCX)", type=["docx"])
    if upload:
        name, data = f"Your document: {upload.name}", upload.getvalue()
else:
    source_id = st.selectbox("Synthetic example (all content is invented)", list(EXAMPLES))
    filename, suggested_rules = EXAMPLES[source_id]
    name, data = f"Synthetic example: {source_id}", (SAMPLES / filename).read_bytes()

# Each source keeps its own rules, so loading an example never overwrites rules written for another document.
# They are saved separately because Streamlit forgets the value of a box that is not on the page.
saved_rules = st.session_state.setdefault("saved_rules", {})
rules_key = f"rules for {source_id}"
if rules_key not in st.session_state:
    st.session_state[rules_key] = saved_rules.get(source_id, suggested_rules)
rules_text = st.text_area("Rules (one per line, in English)", key=rules_key, height=140)
saved_rules[source_id] = rules_text
rules = [line.strip() for line in rules_text.splitlines() if line.strip()]

document = None
if data:
    try:
        document = extract_docx(data)
    except ExtractionError as error:
        st.error(str(error))
    else:
        for warning in document.warnings:
            st.warning(warning)
        with st.expander(f"Extracted text ({len(document.blocks)} blocks)"):
            for block in document.blocks:
                st.text(f"[{block.id}] {block.location}\n{block.text}")

inputs = (name, hashlib.sha256(data).hexdigest() if data else None, tuple(rules))

if st.button("Examine document", type="primary", disabled=not (document and rules)):
    st.session_state.pop("report", None)
    with st.status("Examining...") as progress:
        results = examine(
            document, rules, LLMClient(settings), settings.max_document_chars,
            on_rule_start=lambda i, _: progress.update(label=f"Examining rule {i + 1} of {len(rules)}..."))
        progress.update(label="Examination finished", state="complete")
    st.session_state.report = {"inputs": inputs, "name": name, "results": results,
                               "warnings": document.warnings}

report = st.session_state.get("report")
if report:
    st.header("Results")
    st.text(report["name"])
    if report["inputs"] != inputs:
        st.warning("The rules or document changed after this examination. Run it again to update the results.")
    if report["warnings"]:
        st.warning("Some document content was not examined, so these results are incomplete.\n\n"
                   + "\n".join(f"- {warning}" for warning in report["warnings"]))

    show_status = {Status.VIOLATIONS: st.error, Status.NEEDS_REVIEW: st.warning,
                   Status.NO_VIOLATIONS: st.success, Status.NO_VIOLATIONS_PARTIAL: st.warning,
                   Status.NOT_CHECKED: st.warning}
    for number, result in enumerate(report["results"], 1):
        with st.container(border=True):
            st.subheader(f"Rule {number}")
            st.text(result.rule)
            count = f" ({len(result.findings)})" if result.findings else ""
            show_status[result.status](result.status.value + count)
            if result.error:
                st.text(result.error)
            for finding in result.findings:
                with st.container(border=True):
                    st.text(f"Location: {finding.location}")
                    if finding.evidence is not Evidence.DOCUMENT_LEVEL:
                        st.text(f"Quote: “{finding.quote}”")
                    st.text(f"Why: {finding.explanation}")
                    if finding.evidence is Evidence.UNVERIFIED:
                        st.warning(finding.evidence.value)
                    else:
                        st.caption(finding.evidence.value)
            st.caption(f"{result.seconds:.1f} seconds")
