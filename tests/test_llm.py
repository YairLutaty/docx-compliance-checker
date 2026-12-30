"""The client is tested over real HTTP against a small local stand-in for Ollama."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from checker.llm import LLMClient, LLMError, Settings


@pytest.fixture
def server():
    state = {"context": 32768, "finish": "stop", "content": "{}", "status": 200, "completions": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.reply({"version": "0"} if self.path == "/api/version" else
                       {"models": [{"name": "m:latest", "context_length": state["context"]}]})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/api/generate":
                return self.reply({"done": True})
            state["completions"] += 1
            self.reply({"id": "1", "object": "chat.completion", "created": 0, "model": "m", "choices": [
                {"index": 0, "finish_reason": state["finish"],
                 "message": {"role": "assistant", "content": state["content"]}}]}, state["status"])

        def reply(self, body, status=200):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    state["client"] = LLMClient(Settings(base_url=f"http://127.0.0.1:{http.server_port}/v1", model="m"))
    yield state
    http.shutdown()
    http.server_close()


def test_complete_response_is_returned(server):
    assert server["client"].complete("s", "u", {}) == "{}"


@pytest.mark.parametrize("change", [{"finish": "length"}, {"content": ""}, {"status": 500}])
def test_incomplete_or_failed_response_raises(server, change):
    server.update(change)
    with pytest.raises(LLMError):
        server["client"].complete("s", "u", {})


def test_prompt_larger_than_ollama_context_is_never_sent(server):
    server["context"] = 4096
    with pytest.raises(LLMError, match="context window"):
        server["client"].complete("s", "u", {})
    assert server["completions"] == 0


def test_unreachable_server_raises():
    with pytest.raises(LLMError):
        LLMClient(Settings(base_url="http://127.0.0.1:9/v1")).complete("s", "u", {})
