"""Client for an OpenAI-compatible endpoint, configured by environment variables."""
import json
import os
import urllib.request
from dataclasses import dataclass

from openai import OpenAI, OpenAIError


class LLMError(Exception):
    """The model gave no complete response, or could not have seen the whole prompt."""


@dataclass(frozen=True)
class Settings:
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen3:8b"
    api_key: str = "ollama"  # Ollama ignores it, but the client library requires a value
    reasoning_effort: str = "low"  # empty: do not send the parameter
    timeout_seconds: float = 300
    max_output_tokens: int = 8192
    max_document_chars: int = 60_000

    @classmethod
    def from_env(cls) -> "Settings":
        def read(name, default):
            return type(default)(os.getenv(name, default))
        return cls(
            base_url=read("LLM_BASE_URL", cls.base_url),
            model=read("LLM_MODEL", cls.model),
            api_key=read("LLM_API_KEY", cls.api_key),
            reasoning_effort=read("LLM_REASONING_EFFORT", cls.reasoning_effort),
            timeout_seconds=read("LLM_TIMEOUT_SECONDS", cls.timeout_seconds),
            max_output_tokens=read("LLM_MAX_OUTPUT_TOKENS", cls.max_output_tokens),
            max_document_chars=read("MAX_DOCUMENT_CHARS", cls.max_document_chars),
        )


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = OpenAI(base_url=settings.base_url, api_key=settings.api_key,
                              timeout=settings.timeout_seconds, max_retries=0)

    def complete(self, system: str, user: str, schema: dict) -> str:
        """Return the raw response text, or raise LLMError."""
        self._ensure_prompt_fits(system + user)
        options = {}
        if self.settings.reasoning_effort:
            options["reasoning_effort"] = self.settings.reasoning_effort
        try:
            response = self._client.chat.completions.create(
                model=self.settings.model,
                temperature=0,
                max_tokens=self.settings.max_output_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_schema", "json_schema": {
                    "name": "examination", "strict": True, "schema": schema}},
                **options,
            )
        except OpenAIError as error:
            raise LLMError(f"The LLM request failed: {error}") from error
        if not response.choices:
            raise LLMError("The LLM returned no response.")
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            raise LLMError(f"The LLM response was incomplete (finish reason: {choice.finish_reason}).")
        if not choice.message.content:
            raise LLMError("The LLM returned an empty response.")
        return choice.message.content

    def _ensure_prompt_fits(self, prompt: str) -> None:
        """Ollama silently drops part of an oversized prompt, so compare with its loaded context."""
        context = self._ollama_context_length()
        if context is None:
            return  # not Ollama; hosted APIs reject oversized prompts with an error
        # English averages over 4 characters per token; 3 bytes is deliberately cautious.
        needed = len(prompt.encode()) // 3 + self.settings.max_output_tokens
        if needed > context:
            raise LLMError(
                f"The document may not fit the model's context window (about {needed} tokens needed, "
                f"{context} available). Increase OLLAMA_CONTEXT_LENGTH and restart Ollama, "
                "or use a shorter document.")

    def _ollama_context_length(self) -> int | None:
        root = self.settings.base_url.rstrip("/").removesuffix("/v1")
        try:
            with urllib.request.urlopen(root + "/api/version", timeout=5) as response:
                if "version" not in json.load(response):
                    return None
        except (OSError, ValueError):
            return None
        try:
            # A request without a prompt only loads the model, which fixes its context length.
            body = json.dumps({"model": self.settings.model}).encode()
            request = urllib.request.Request(root + "/api/generate", body, {"Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=self.settings.timeout_seconds).close()
            with urllib.request.urlopen(root + "/api/ps", timeout=5) as response:
                for model in json.load(response)["models"]:
                    if self.settings.model in (model["name"], model["name"].removesuffix(":latest")):
                        return int(model["context_length"])
        except (OSError, ValueError, KeyError) as error:
            raise LLMError(f"Ollama could not load the model '{self.settings.model}': {error}") from error
        raise LLMError("Could not determine the context window of the loaded Ollama model.")
