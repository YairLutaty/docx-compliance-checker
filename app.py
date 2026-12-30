"""Streamlit interface. All examination logic lives in the `checker` package.

Document and model text is shown with st.text, never as Markdown: it is untrusted, and Markdown
could make the browser load remote images.
"""
import hashlib

import streamlit as st

from checker.analysis import Evidence, Status, examine
from checker.extraction import ExtractionError, extract_docx
from checker.llm import LLMClient, Settings

DEFAULT_RULES = "Do not disclose numerical system performance information."

st.set_page_config(page_title="Document compliance checker")
settings = Settings.from_env()

st.title("Document compliance checker")
st.caption(f"Model: {settings.model} on {settings.server_name}")

rules_text = st.text_area("Rules (one per line, in English)", DEFAULT_RULES, height=140)
upload = st.file_uploader("Document (DOCX)", type=["docx"])
rules = [line.strip() for line in rules_text.splitlines() if line.strip()]

document = None
if upload:
    try:
        document = extract_docx(upload.getvalue())
    except ExtractionError as error:
        st.error(str(error))
    else:
        for warning in document.warnings:
            st.warning(warning)
        with st.expander(f"Extracted text ({len(document.blocks)} blocks)"):
            for block in document.blocks:
                st.text(f"[{block.id}] {block.location}\n{block.text}")

inputs = (hashlib.sha256(upload.getvalue()).hexdigest() if upload else None, tuple(rules))

if st.button("Examine document", type="primary", disabled=not (document and rules)):
    st.session_state.pop("report", None)
    with st.status("Examining...") as progress:
        results = examine(
            document, rules, LLMClient(settings), settings.max_document_chars,
            on_rule_start=lambda i, _: progress.update(label=f"Examining rule {i + 1} of {len(rules)}..."))
        progress.update(label="Examination finished", state="complete")
    st.session_state.report = {"inputs": inputs, "file": upload.name, "results": results,
                               "warnings": document.warnings}

report = st.session_state.get("report")
if report:
    st.header("Results")
    st.text(f"Document: {report['file']}")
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
