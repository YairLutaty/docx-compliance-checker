"""The prompt and model settings were frozen after the development benchmark (see evaluation/README.md)."""
import hashlib

from checker.analysis import SYSTEM_PROMPT
from checker.llm import Settings


def test_prompt_and_settings_match_the_recorded_freeze():
    assert hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest() == (
        "940365e6b5a52d573979e3f2890873afb4a886b97140bce00b11af251b5d5db1")
    settings = Settings()
    assert (settings.model, settings.reasoning_effort, settings.max_output_tokens) == ("qwen3:8b", "low", 4096)
