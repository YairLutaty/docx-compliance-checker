"""Command-line tests with a scripted model."""
import json
import re
from pathlib import Path

import pytest

import checker.__main__ as cli
from checker.llm import LLMError
from scripts.make_sample import PATH as SAMPLE

ROOT = Path(__file__).parent.parent
FINDING = json.dumps({"findings": [{"kind": "quoted", "block_id": "B4", "quote": "50 km", "explanation": "why"}]})


@pytest.fixture
def model(monkeypatch):
    """Set model.responses; the rules it was asked about are collected in model.rules."""
    class Scripted:
        responses, rules = [], []

        def __init__(self, settings):
            pass

        def complete(self, system, user, schema):
            self.rules.append(user.split("\n")[1])
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
    Scripted.responses, Scripted.rules = [], []
    monkeypatch.setattr(cli, "LLMClient", Scripted)
    return Scripted


def test_json_output_has_every_field(model, capsys):
    model.responses = [FINDING]
    assert cli.main([str(SAMPLE), "--json", "--rule", "No numbers."]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["document"] == "synthetic_system.docx"
    assert output["coverage_warnings"] == []
    (result,) = output["results"]
    assert (result["rule"], result["status"], result["error"]) == ("No numbers.", "Violations found", "")
    assert result["findings"] == [{"location": 'Paragraph 3 (under "System Overview")', "quote": "50 km",
                                   "explanation": "why", "evidence": "Quote verified"}]


def test_text_output_is_readable(model, capsys):
    model.responses = [FINDING.replace("50 km", "60 km")]
    assert cli.main([str(SAMPLE), "--rule", "No numbers."]) == 0
    output = capsys.readouterr().out
    for expected in ("Rule 1: No numbers.", "Status: Needs review", "Quote: 60 km",
                     "Evidence: Needs review – quote not verified"):
        assert expected in output


def test_rules_from_arguments_and_file_are_combined(model, tmp_path):
    rules = tmp_path / "rules.txt"
    rules.write_text("\n second \n\nthird\n", encoding="utf-8")
    model.responses = ['{"findings": []}'] * 3
    assert cli.main([str(SAMPLE), "--rule", "first", "--rules-file", str(rules)]) == 0
    assert model.rules == ["first", "second", "third"]


def test_unchecked_rule_sets_the_exit_code_and_others_are_reported(model, capsys):
    model.responses = [LLMError("offline"), '{"findings": []}']
    assert cli.main([str(SAMPLE), "--json", "--rule", "a", "--rule", "b"]) == 1
    results = json.loads(capsys.readouterr().out)["results"]
    assert [(r["status"], r["error"]) for r in results] == [("Not checked", "offline"), ("No violations found", "")]


@pytest.mark.parametrize("arguments", [
    [str(SAMPLE)], [str(SAMPLE), "--rule", "  "], ["missing.docx", "--rule", "a"], [__file__, "--rule", "a"],
    [str(SAMPLE), "--rules-file", "missing.txt"], [str(SAMPLE), "--rules-file", str(SAMPLE)]])
def test_unusable_input_exits_with_2(model, arguments, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2
    assert model.rules == [] and capsys.readouterr().out == ""


def test_invalid_setting_is_reported_without_its_value(model, monkeypatch, capsys):
    monkeypatch.setenv("LLM_CONTEXT_TOKENS", "CANARY")
    with pytest.raises(SystemExit) as error:
        cli.main([str(SAMPLE), "--rule", "a"])
    assert error.value.code == 2 and "CANARY" not in capsys.readouterr().err


def test_skill_metadata_follows_the_agent_skills_format():
    skill = ROOT / "skills" / "document-compliance-check" / "SKILL.md"
    header = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", skill.read_text(encoding="utf-8"))
    assert header[1] == skill.parent.name and re.fullmatch(r"[a-z0-9-]{1,64}", header[1])
    assert len(header[2]) <= 1024
