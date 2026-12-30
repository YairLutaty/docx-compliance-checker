"""Client for an OpenAI-compatible endpoint, configured by environment variables.

Every LLMError message is fixed text written here. Provider error text is never included, because it
can contain credentials or document content.
"""
import http.client
import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Annotated, Literal
from urllib.parse import urlsplit

import openai
from pydantic import BaseModel, Field, ValidationError

from .validation import parse_json

for _name in ("httpx", "httpx2"):  # the OpenAI library may use either; INFO messages contain request URLs
    logging.getLogger(_name).setLevel(logging.WARNING)

MESSAGE_FORMAT_TOKENS = 512  # allowance for the markup a server adds around the messages

# The first matching type is used, so subclasses come before their parents.
_REQUEST_ERRORS = (
    (openai.APITimeoutError, "The LLM request timed out."),
    (openai.APIConnectionError, "Could not connect to the LLM server."),
    ((openai.AuthenticationError, openai.PermissionDeniedError),
     "The LLM server rejected the credentials. Check LLM_API_KEY."),
    (openai.NotFoundError, "The LLM server did not find the model or address. Check LLM_MODEL and LLM_BASE_URL."),
    (openai.RateLimitError, "The LLM server refused the request because of a rate or usage limit."),
    (openai.InternalServerError, "The LLM server reported an internal error."),
    (openai.APIStatusError, "The LLM server rejected the request."),
)


class LLMError(Exception):
    """The model gave no usable response, or might not have seen the whole prompt."""


@dataclass(frozen=True)
class Settings:
    base_url: str = field(default="http://localhost:11434/v1", repr=False)
    model: str = "qwen3:8b"
    api_key: str = field(default="ollama", repr=False)  # Ollama ignores it, but the library requires a value
    reasoning_effort: str = "low"  # empty: do not send the parameter
    timeout_seconds: float = 300
    max_output_tokens: int = 4096
    context_tokens: int = 0  # needed for servers other than Ollama; 0: ask Ollama
    max_document_chars: int = 60_000

    @classmethod
    def from_env(cls) -> "Settings":
        def read(name, default):
            return type(default)(os.getenv(name, default))
        return cls(
            base_url=read("LLM_BASE_URL", "http://localhost:11434/v1"),
            model=read("LLM_MODEL", cls.model),
            api_key=read("LLM_API_KEY", "ollama"),
            reasoning_effort=read("LLM_REASONING_EFFORT", cls.reasoning_effort),
            timeout_seconds=read("LLM_TIMEOUT_SECONDS", cls.timeout_seconds),
            max_output_tokens=read("LLM_MAX_OUTPUT_TOKENS", cls.max_output_tokens),
            context_tokens=read("LLM_CONTEXT_TOKENS", cls.context_tokens),
            max_document_chars=read("MAX_DOCUMENT_CHARS", cls.max_document_chars),
        )

    @property
    def server_name(self) -> str:
        """Host only: the rest of the URL could contain credentials."""
        try:
            return urlsplit(self.base_url).hostname or "unknown server"
        except ValueError:
            return "unknown server"


class _Message(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str = Field(min_length=1)
    error: None = None
    refusal: Literal[""] | None = None
    function_call: None = None
    tool_calls: Annotated[list, Field(max_length=0)] | None = None


class _Choice(BaseModel):
    finish_reason: Literal["stop"]
    message: _Message
    error: None = None


class _Envelope(BaseModel):
    """The only response shape accepted: one complete answer, with no error or refusal.

    Other fields are ignored, because providers add their own metadata.
    """
    choices: list[_Choice] = Field(min_length=1, max_length=1)
    error: None = None


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    def complete(self, system: str, user: str, schema: dict) -> str:
        """Return the text of one complete response, or raise LLMError."""
        self._ensure_prompt_fits(system + user + json.dumps(schema))
        body = self._request(system, user, schema)
        try:
            return _Envelope.model_validate(parse_json(body)).choices[0].message.content
        except ValidationError as error:
            if any(e["loc"][-1:] == ("finish_reason",) for e in error.errors()):
                raise LLMError("The LLM response was incomplete.") from None
            raise LLMError("The LLM server returned an error, a refusal or an invalid response.") from None
        except (ValueError, RecursionError):
            raise LLMError("The LLM server returned an invalid response.") from None

    def _request(self, system: str, user: str, schema: dict) -> str:
        options = {}
        if self.settings.reasoning_effort:
            options["reasoning_effort"] = self.settings.reasoning_effort
        try:
            client = openai.OpenAI(base_url=self.settings.base_url, api_key=self.settings.api_key,
                                   timeout=self.settings.timeout_seconds, max_retries=0)
            return client.chat.completions.with_raw_response.create(
                model=self.settings.model,
                temperature=0,
                max_tokens=self.settings.max_output_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_schema", "json_schema": {
                    "name": "examination", "strict": True, "schema": schema}},
                **options,
            ).text
        except Exception as error:  # nothing raised here may reach the user unfiltered
            message = next((text for kind, text in _REQUEST_ERRORS if isinstance(error, kind)),
                           "The LLM request failed.")
            raise LLMError(message) from None

    def _ensure_prompt_fits(self, prompt: str) -> None:
        """Refuse any prompt that might not fit: Ollama silently drops part of an oversized one."""
        # Not a token count but an upper estimate: a byte-level tokenizer such as Qwen's never
        # produces more tokens than bytes. Ordinary English needs about a quarter of this.
        prompt_bound = len(prompt.encode()) + MESSAGE_FORMAT_TOKENS
        # With reasoning on, the reasoning and the answer may each use the full output allowance.
        output_bound = self.settings.max_output_tokens * (2 if self.settings.reasoning_effort else 1)
        context = self._context_tokens()
        if prompt_bound + output_bound > context:
            raise LLMError(
                f"The document may not fit the model's context window. Up to {prompt_bound + output_bound:,} "
                f"tokens could be needed (a cautious estimate) and {context:,} are available. Use a shorter "
                "document or a larger context; see the README.")

    def _context_tokens(self) -> int:
        """Context size of the model. Raises LLMError if it cannot be established."""
        ollama = self._ollama_root()
        if ollama:
            return self._ollama_context(ollama)
        if self.settings.context_tokens > 0:
            return self.settings.context_tokens
        raise LLMError("The model's context size is unknown, so a complete examination cannot be guaranteed. "
                       "Set LLM_CONTEXT_TOKENS.")

    def _ollama_root(self) -> str | None:
        """Base address if the server is Ollama, None if it answers but is something else."""
        root = self.settings.base_url.rstrip("/").removesuffix("/v1")
        try:
            with urllib.request.urlopen(root + "/api/version", timeout=5) as response:
                body = response.read(10_000).decode()
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return None
            raise LLMError("The LLM server reported an internal error.") from None
        except (OSError, ValueError, http.client.HTTPException):
            raise LLMError("Could not connect to the LLM server.") from None
        try:
            return root if "version" in parse_json(body) else None
        except (ValueError, TypeError):
            return None

    def _ollama_context(self, root: str) -> int:
        try:
            # A request without a prompt only loads the model, which fixes its context length.
            body = json.dumps({"model": self.settings.model}).encode()
            request = urllib.request.Request(root + "/api/generate", body, {"Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=self.settings.timeout_seconds).close()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise LLMError("Ollama does not have this model. Download it with 'ollama pull'.") from None
            raise LLMError("Ollama could not load the model.") from None
        except (OSError, ValueError, http.client.HTTPException):
            raise LLMError("Ollama could not load the model.") from None
        try:
            with urllib.request.urlopen(root + "/api/ps", timeout=5) as response:
                models = parse_json(response.read().decode())["models"]
            names = (self.settings.model, self.settings.model + ":latest")
            sizes = [model["context_length"] for model in models if model["name"] in names]
            if sizes and all(type(size) is int and size == sizes[0] > 0 for size in sizes):
                return sizes[0]
        except (OSError, RecursionError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
            pass
        raise LLMError("Could not determine the context size of the Ollama model, so a complete "
                       "examination cannot be guaranteed.")
