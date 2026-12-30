"""Browser page logic with a scripted model, using Streamlit's own test runner."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from checker.extraction import extract_docx

APP = Path(__file__).parent.parent / "app.py"
STALE = "changed after this examination"


@pytest.fixture
def app(monkeypatch):
    class Scripted:
        def __init__(self, settings):
            pass

        def complete(self, system, user, schema):
            return '{"findings": []}'
    monkeypatch.setattr("checker.llm.LLMClient", Scripted)
    page = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not page.exception
    return page


def texts(page):
    return [element.value for element in page.text]


def is_stale(page):
    return any(STALE in warning.value for warning in page.warning)


def choose_examples(page):
    return page.radio[0].set_value("Try a synthetic example").run()


def test_upload_is_the_default_and_nothing_can_run_without_a_document(app):
    assert app.radio[0].value == "Upload my own DOCX"
    assert app.button[0].disabled


def test_every_example_loads_rules_and_is_labelled_synthetic(app):
    choose_examples(app)
    options = app.selectbox[0].options
    assert len(options) == 3
    for option in options:
        app.selectbox[0].set_value(option).run()
        assert app.text_area[0].value.strip()
        app.button[0].click().run()
        assert not app.exception
        assert f"Synthetic example: {option}" in texts(app)
        assert not is_stale(app)


def test_example_files_contain_a_synthetic_notice_and_no_unread_content():
    for path in (APP.parent / "samples").glob("*.docx"):
        document = extract_docx(path.read_bytes())
        assert document.blocks[0].text == "Synthetic example document"
        assert document.warnings == []


def test_changing_the_rules_example_or_source_marks_results_stale(app):
    choose_examples(app)
    app.button[0].click().run()
    original = app.text_area[0].value
    app.text_area[0].set_value("Another rule.").run()
    assert is_stale(app)
    app.text_area[0].set_value(original).run()
    assert not is_stale(app)
    app.selectbox[0].set_value(app.selectbox[0].options[1]).run()
    assert is_stale(app)
    app.radio[0].set_value("Upload my own DOCX").run()
    assert is_stale(app) and app.button[0].disabled


def test_each_source_keeps_its_own_edited_rules(app):
    app.text_area[0].set_value("My own rule.").run()
    choose_examples(app)
    assert app.text_area[0].value != "My own rule."
    app.text_area[0].set_value("Edited example rule.").run()
    app.radio[0].set_value("Upload my own DOCX").run()
    assert app.text_area[0].value == "My own rule."
    choose_examples(app)
    assert app.text_area[0].value == "Edited example rule."
