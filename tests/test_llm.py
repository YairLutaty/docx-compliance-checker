"""The client is tested over real HTTP against a small local stand-in for a model server."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from checker.analysis import Status, examine
from checker.extraction import Block, ExtractedDocument
from checker.llm import LLMClient, LLMError, Settings

CANARY = "SYNTHETIC_CANARY"
DOCUMENT = ExtractedDocument([Block("B1", "Paragraph 1", "text")])


def envelope(content='{"findings": []}', finish="stop", **extra):
    message = {"role": "assistant", "content": content, **extra.pop("message", {})}
    return {"choices": [{"index": 0, "finish_reason": finish, "message": message, **extra.pop("choice", {})}],
            **extra}


class FakeServer:
    def __init__(self):
        self.version = (200, {"version": "0"})
        self.load = (200, {"done": True})
        self.ps = (200, {"models": [{"name": "m:latest", "context_length": 32768}]})
        self.completions = [(200, envelope())]  # the last one repeats
        self.requests = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.reply(*(fake.version if self.path == "/api/version" else fake.ps))

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/api/generate":
                    return self.reply(*fake.load)
                fake.requests += 1
                self.reply(*(fake.completions.pop(0) if len(fake.completions) > 1 else fake.completions[0]))

            def reply(self, status, body):
                data = (body if isinstance(body, str) else json.dumps(body)).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def client(self, **settings):
        defaults = {"base_url": f"http://127.0.0.1:{self.http.server_port}/v1", "model": "m", "api_key": CANARY}
        return LLMClient(Settings(**(defaults | settings)))


@pytest.fixture
def server():
    fake = FakeServer()
    yield fake
    fake.http.shutdown()
    fake.http.server_close()


def test_complete_response_is_returned(server):
    assert server.client().complete("s", "u", {}) == '{"findings": []}'


# --- Response validation ---

INVALID_RESPONSES = {
    "provider error beside an answer": envelope(error={"message": CANARY}),
    "choice error": envelope(choice={"error": {"message": CANARY}}),
    "refusal": envelope(message={"refusal": "no"}),
    "tool call": envelope(message={"tool_calls": [{"id": "1"}]}),
    "message error": envelope(message={"error": {"message": CANARY}}),
    "function call": envelope(message={"function_call": {"name": "f", "arguments": "{}"}}),
    "wrong role": envelope(message={"role": "user"}),
    "null message": {"choices": [{"finish_reason": "stop", "message": None}]},
    "missing message": {"choices": [{"finish_reason": "stop"}]},
    "null content": envelope(content=None),
    "empty content": envelope(content=""),
    "cut off": envelope(finish="length"),
    "no finish reason": envelope(finish=None),
    "no choices": {"choices": []},
    "two choices": {"choices": envelope()["choices"] * 2},
    "null body": "null",
    "not JSON": f"<html>{CANARY}</html>",
    "repeated envelope key": '{"error": {"message": "x"}, "error": null, ' + json.dumps(envelope())[1:],
    "repeated findings key": envelope(content='{"findings":[{}],"findings":[]}'),
    "malformed finding": envelope(content='{"findings":[{}]}'),
}


@pytest.mark.parametrize("body", INVALID_RESPONSES.values(), ids=INVALID_RESPONSES.keys())
def test_invalid_response_is_not_checked_and_the_next_rule_still_runs(server, body):
    server.completions = [(200, body), (200, envelope())]
    first, second = examine(DOCUMENT, ["a", "b"], server.client(), 10_000)
    assert first.status is Status.NOT_CHECKED
    assert first.error and CANARY not in first.error
    assert second.status is Status.NO_VIOLATIONS


def test_harmless_provider_metadata_is_accepted(server):
    server.completions = [(200, envelope(
        id="1", usage={"total_tokens": 5}, error=None, choice={"logprobs": None},
        message={"refusal": None, "tool_calls": None, "function_call": None, "reasoning": "...", "annotations": []}))]
    assert server.client().complete("s", "u", {}) == '{"findings": []}'
    del server.completions[0][1]["choices"][0]["message"]["role"]
    assert server.client().complete("s", "u", {}) == '{"findings": []}'


# --- Credential protection ---

@pytest.mark.parametrize("status, expected", [
    (400, "rejected the request"), (401, "credentials"), (403, "credentials"), (404, "did not find"),
    (429, "limit"), (500, "internal error"), (503, "internal error")])
def test_provider_errors_are_replaced_by_safe_messages(server, status, expected, capfd, caplog):
    server.completions = [(status, {"error": {"message": f"Bad key: {CANARY}"}})]
    (result,) = examine(DOCUMENT, ["a"], server.client(), 10_000)
    assert result.status is Status.NOT_CHECKED
    assert expected in result.error
    output = capfd.readouterr()
    assert CANARY not in result.error + output.out + output.err + caplog.text


def test_request_logging_does_not_expose_the_endpoint_or_key(server):
    """Run separately, because logging must be configured the way an ordinary program does it."""
    program = """if True:
        import logging, sys
        logging.basicConfig(level=logging.INFO)
        from checker.llm import LLMClient, Settings
        if sys.argv[2] == "control":
            for name in ("httpx", "httpx2"):
                logging.getLogger(name).setLevel(logging.INFO)
        print(LLMClient(Settings(base_url=sys.argv[1], model="m", api_key="KEY_CANARY",
                                 context_tokens=32768)).complete("s", "u", {}))
    """
    url = f"http://127.0.0.1:{server.http.server_port}/PATH_CANARY/v1"

    def output(mode):
        done = subprocess.run([sys.executable, "-c", program, url, mode], capture_output=True, text=True, check=True)
        return done.stdout + done.stderr

    protected = output("protected")
    assert "findings" in protected and "PATH_CANARY" not in protected and "KEY_CANARY" not in protected
    assert "PATH_CANARY" in output("control")  # without the protection, the URL is logged


def test_credentials_in_the_endpoint_are_never_shown():
    settings = Settings(base_url=f"http://user:{CANARY}@127.0.0.1:9/v1?key={CANARY}", api_key=CANARY)
    with pytest.raises(LLMError) as error:
        LLMClient(settings).complete("s", "u", {})
    assert CANARY not in f"{error.value}{settings}{settings.server_name}"
    assert settings.server_name == "127.0.0.1"


# --- Context window ---

def test_dense_numerical_document_from_the_review_is_never_sent(server):
    text = "The maximum detection range is 50 km.\nAppendix: readings\n" + "1,2," * 10200 + "END"
    (result,) = examine(ExtractedDocument([Block("B1", "Paragraph 1", text)]), ["a"], server.client(), 60_000)
    assert result.status is Status.NOT_CHECKED
    assert "context window" in result.error
    assert server.requests == 0


@pytest.mark.parametrize("effort, reserved", [("low", 8192), ("", 4096)])
def test_context_boundary_is_exact(server, effort, reserved):
    client = server.client(reasoning_effort=effort)
    room = 32768 - reserved - 512 - len("s") - len("{}")
    client.complete("s", "é" * (room // 2) + "u" * (room % 2), {})  # é is two bytes
    with pytest.raises(LLMError, match="context window"):
        client.complete("s", "é" * (room // 2) + "u" * (room % 2 + 1), {})
    assert server.requests == 1


@pytest.mark.parametrize("change", [
    {"version": (500, {})}, {"load": (500, {})}, {"load": (404, {})}, {"ps": (500, {})}, {"ps": (200, "oops")},
    {"ps": (200, {"models": []})}, {"ps": (200, {"models": [{"name": "m:latest"}]})},
    {"ps": (200, {"models": [{"name": "m:latest", "context_length": 0}]})},
    {"ps": (200, {"models": [{"name": "m:latest", "context_length": n} for n in (32768, 65536)]})},
    {"ps": (200, '{"models": [{"name": "m:latest", "context_length": 32768, "context_length": 65536}]}')}])
@pytest.mark.parametrize("context_tokens", [0, 100_000])
def test_unknown_ollama_context_is_never_bypassed(server, change, context_tokens):
    vars(server).update(change)
    with pytest.raises(LLMError):
        server.client(context_tokens=context_tokens).complete("s", "u", {})
    assert server.requests == 0


@pytest.mark.parametrize("version", [(404, {}), (200, "<html>"), (200, {"other": 1})])
def test_other_providers_need_an_explicit_context(server, version):
    server.version = version
    with pytest.raises(LLMError, match="LLM_CONTEXT_TOKENS"):
        server.client().complete("s", "u", {})
    assert server.requests == 0
    assert server.client(context_tokens=32768).complete("s", "u", {}) == '{"findings": []}'
    with pytest.raises(LLMError, match="context window"):
        server.client(context_tokens=9000).complete("s", "u" * 1000, {})


def test_unreachable_server_raises():
    with pytest.raises(LLMError, match="connect"):
        LLMClient(Settings(base_url="http://127.0.0.1:9/v1")).complete("s", "u", {})
