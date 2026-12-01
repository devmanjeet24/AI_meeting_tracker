"""The spike script is tested against a tiny fake of Google's Calendar API running on localhost."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))
import meet_spike


def fake_google(mode):
    """mode: 'ok' | 'pending_then_ok' | 'no_link' | 'denied' | 'scope'"""
    log = {"requests": [], "polls": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            log["requests"].append(("POST", self.path, self.headers.get("Authorization"), body))
            if mode == "denied":
                return self._send(400, {"error": {"code": 400, "message": "Invalid conference type value.", "errors": [{"reason": "invalidConferenceType"}]}})
            if mode == "scope":
                return self._send(403, {"error": {"code": 403, "message": "Request had insufficient authentication scopes.", "errors": [{"reason": "insufficientPermissions"}]}})
            ev = {"id": "evt1", "conferenceData": {"createRequest": {"status": {"statusCode": "pending"}}}}
            if mode == "ok":
                ev = {"id": "evt1", "hangoutLink": "https://meet.google.com/abc-defg-hij", "conferenceData": {"entryPoints": []}}
            if mode == "no_link":
                ev = {"id": "evt1", "conferenceData": {"createRequest": {"status": {"statusCode": "failure"}}}}
            self._send(200, ev)

        def do_GET(self):
            log["polls"] += 1
            log["requests"].append(("GET", self.path, self.headers.get("Authorization"), None))
            self._send(200, {"id": "evt1", "hangoutLink": "https://meet.google.com/xyz-uvwx-yz1", "conferenceData": {}})

        def do_DELETE(self):
            log["requests"].append(("DELETE", self.path, self.headers.get("Authorization"), None))
            self.send_response(204); self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, log


@pytest.fixture()
def google(monkeypatch):
    servers = []

    def make(mode):
        srv, log = fake_google(mode)
        servers.append(srv)
        monkeypatch.setattr(meet_spike, "BASE", f"http://127.0.0.1:{srv.server_address[1]}")
        return log

    yield make
    for s in servers:
        s.shutdown()


def test_a_link_in_the_first_answer_is_reported_and_the_event_is_deleted(google):
    log = google("ok")
    ok, msg, link = meet_spike.run("tok-123", sleep=lambda s: None)
    assert ok and link == "https://meet.google.com/abc-defg-hij" and "Meet link" in msg
    assert [r[0] for r in log["requests"]] == ["POST", "DELETE"]                       # cleaned up
    post = log["requests"][0]
    assert "conferenceDataVersion=1" in post[1] and "sendUpdates=none" in post[1]       # asks for Meet and never emails anybody
    assert post[3]["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"
    assert post[2] == "Bearer tok-123"


def test_it_waits_for_the_asynchronously_created_link(google):
    log = google("pending_then_ok")
    ok, _, link = meet_spike.run("t", sleep=lambda s: None)
    assert ok and link.endswith("xyz-uvwx-yz1") and log["polls"] == 1 and log["requests"][-1][0] == "DELETE"


def test_a_failed_conference_request_is_a_clear_no_and_still_cleans_up(google):
    log = google("no_link")
    ok, msg, link = meet_spike.run("t", sleep=lambda s: None)
    assert not ok and link is None and "did not add a Meet link" in msg and log["requests"][-1][0] == "DELETE"


def test_an_account_that_cannot_create_meet_gets_googles_own_reason(google):
    log = google("denied")
    ok, msg, link = meet_spike.run("t")
    assert not ok and "Invalid conference type" in msg and "invalidConferenceType" in msg
    assert [r[0] for r in log["requests"]] == ["POST"]                                  # nothing was created, so nothing to delete


def test_a_token_without_the_calendar_scope_says_so(google):
    google("scope")
    ok, msg, _ = meet_spike.run("t")
    assert not ok and "insufficient authentication scopes" in msg


def test_the_token_is_never_printed(google, monkeypatch, capsys):
    google("ok")
    monkeypatch.setenv("GOOGLE_ACCESS_TOKEN", "SECRET-TOKEN-VALUE")
    with pytest.raises(SystemExit) as e:
        meet_spike.main()
    out = capsys.readouterr()
    assert e.value.code == 0 and "RESULT: YES" in out.out and "SECRET-TOKEN-VALUE" not in out.out + out.err


def test_without_a_token_it_explains_how_instead_of_crashing(monkeypatch):
    monkeypatch.delenv("GOOGLE_ACCESS_TOKEN", raising=False)
    with pytest.raises(SystemExit) as e:
        meet_spike.main()
    assert "oauthplayground" in str(e.value)


def test_an_unreachable_google_is_reported_not_raised(monkeypatch):
    monkeypatch.setattr(meet_spike, "BASE", "http://127.0.0.1:9")                       # nothing listens there
    ok, msg, _ = meet_spike.run("t")
    assert not ok and "Could not reach Google" in msg
