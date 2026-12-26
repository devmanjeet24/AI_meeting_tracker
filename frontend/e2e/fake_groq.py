"""Tiny OpenAI-compatible stand-in for Groq, used only by the e2e tests (no real key, no network)."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANALYSIS = {
    "summary": "The team agreed to ship the beta on Friday.",
    "decisions": ["Ship the beta on Friday"],
    "topics": ["beta", "launch"],
    "sentiment": "Positive",
    "risks": ["Tight deadline"],
    "follow_up_email": "Hi team, thanks for the sync. Beta ships Friday.",
    "action_items": [
        {"task": "Write release notes", "owner": "Priya", "priority": "High", "deadline": "2099-01-15"},
        {"task": "Test the signup flow", "owner": "Rahul", "priority": "Medium", "deadline": ""},
    ],
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        text = " ".join(str(m.get("content")) for m in body.get("messages", []))
        content = json.dumps(ANALYSIS) if "Return JSON only" in text else "The beta ships on Friday."
        out = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "fake",
                          "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
                          "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 5055), H).serve_forever()
