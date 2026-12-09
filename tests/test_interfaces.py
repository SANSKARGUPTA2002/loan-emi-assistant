"""Interface tests: HTTP routing, the http.server handler, a real server (when sockets are allowed), the CLI, config."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from loan_assistant.config import load_env_file, parse_faults, settings_from_env
from loan_assistant.server import MAX_BODY_BYTES, Router, make_handler, make_server
from tests.helpers import ROOT, make_bot


def post(router, path, payload):
    status, ctype, body = router.handle("POST", path, json.dumps(payload).encode("utf-8"))
    return status, json.loads(body.decode("utf-8"))


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.router = Router(make_bot())

    def test_health_tools_and_index(self):
        self.assertEqual(self.router.handle("GET", "/api/health")[0], 200)
        status, ctype, body = self.router.handle("GET", "/api/tools")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["tools"]), 6)
        status, ctype, body = self.router.handle("GET", "/")
        self.assertEqual((status, ctype), (200, "text/html; charset=utf-8"))
        self.assertIn(b"Loan EMI &amp; Eligibility Assistant", body)

    def test_chat_returns_reply_state_and_tool_calls(self):
        status, data = post(self.router, "/api/chat", {"session_id": "u1", "message": "I earn 80,000 a month and need a 6 lakh loan for 4 years"})
        self.assertEqual(status, 200)
        self.assertEqual(data["stage"], "QUOTED")
        self.assertIn("₹15,653", data["reply"])
        self.assertEqual(data["state"]["slots"], {"monthly_income": 80000, "loan_amount": 600000, "tenure_months": 48})
        self.assertEqual([c["name"] for c in data["tool_calls"]], ["lookup_interest_rate", "calculate_emi", "check_eligibility"])
        self.assertTrue(data["suggestions"])
        self.assertEqual(data["session_id"], "u1")

    def test_after_a_submission_the_status_suggestion_names_the_new_application(self):
        for message in ["I earn 80,000 a month and need a 6 lakh loan for 4 years", "submit", "yes"]:
            status, data = post(self.router, "/api/chat", {"session_id": "chip", "message": message})
        self.assertEqual(data["stage"], "SUBMITTED")
        self.assertIn("Status of LN-100004", data["suggestions"])

    def test_state_is_kept_between_requests_and_sessions_are_separate(self):
        post(self.router, "/api/chat", {"session_id": "a", "message": "I need a loan"})
        post(self.router, "/api/chat", {"session_id": "a", "message": "50000"})
        status, _, body = self.router.handle("GET", "/api/session/a")
        self.assertEqual(json.loads(body)["slots"]["monthly_income"], 50_000)
        _, _, other = self.router.handle("GET", "/api/session/b")
        self.assertIsNone(json.loads(other)["slots"]["monthly_income"])

    def test_reset_clears_the_session(self):
        post(self.router, "/api/chat", {"session_id": "r", "message": "I need a loan"})
        self.assertEqual(post(self.router, "/api/reset", {"session_id": "r"})[1]["status"], "reset")
        _, _, body = self.router.handle("GET", "/api/session/r")
        self.assertEqual(json.loads(body)["stage"], "NEW")

    def test_session_id_is_generated_when_omitted(self):
        status, data = post(self.router, "/api/chat", {"message": "hello"})
        self.assertEqual(status, 200)
        self.assertRegex(data["session_id"], r"^[0-9a-f]{12}$")

    def test_bad_requests_get_clear_4xx_errors(self):
        cases = [
            ("POST", "/api/chat", b"not json", 400),
            ("POST", "/api/chat", b"[1, 2]", 400),
            ("POST", "/api/chat", json.dumps({"session_id": "x"}).encode(), 400),            # no message
            ("POST", "/api/chat", json.dumps({"session_id": "x", "message": 5}).encode(), 400),
            ("POST", "/api/chat", json.dumps({"session_id": "bad id!", "message": "hi"}).encode(), 400),
            ("POST", "/api/chat", b"x" * (MAX_BODY_BYTES + 1), 413),
            ("POST", "/api/nothing", b"{}", 404),
            ("GET", "/api/nothing", b"", 404),
            ("GET", "/api/session/bad%20id", b"", 400),
            ("PUT", "/api/chat", b"{}", 405),
        ]
        for method, path, body, want in cases:
            status, _, payload = self.router.handle(method, path, body)
            self.assertEqual(status, want, (method, path, body[:20]))
            self.assertIn("error", json.loads(payload))


def over_socketpair(router, raw_request: bytes):
    """Run the real http.server handler against an in-process socket pair (no TCP port needed)."""
    a, b = socket.socketpair()
    try:
        b.sendall(raw_request)
        make_handler(router)(a, ("127.0.0.1", 0), None)  # constructing the handler serves exactly one request
        a.close()
        chunks = []
        while True:
            data = b.recv(65536)
            if not data:
                break
            chunks.append(data)
    finally:
        b.close()
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    return int(head.split(b"\r\n")[0].split()[1]), head.decode("iso-8859-1"), body


class HttpHandlerTests(unittest.TestCase):
    def setUp(self):
        self.router = Router(make_bot())

    def test_post_chat_through_the_http_layer(self):
        payload = json.dumps({"session_id": "h1", "message": "I earn 90k a month. I need 8 lakh for 5 years"}).encode()
        raw = b"POST /api/chat HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: " + str(len(payload)).encode() + b"\r\n\r\n" + payload
        status, head, body = over_socketpair(self.router, raw)
        self.assertEqual(status, 200)
        self.assertIn("Content-Type: application/json; charset=utf-8", head)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("₹17,998", data["reply"])  # non-ASCII survives the wire encoding

    def test_get_health(self):
        status, _, body = over_socketpair(self.router, b"GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual((status, json.loads(body)), (200, {"status": "ok"}))

    def test_oversized_and_malformed_content_length_are_rejected_before_reading(self):
        big = b"POST /api/chat HTTP/1.1\r\nHost: x\r\nContent-Length: " + str(MAX_BODY_BYTES + 1).encode() + b"\r\n\r\n"
        self.assertEqual(over_socketpair(self.router, big)[0], 413)
        bad = b"POST /api/chat HTTP/1.1\r\nHost: x\r\nContent-Length: abc\r\n\r\n"
        self.assertEqual(over_socketpair(self.router, bad)[0], 400)


class RealServerTests(unittest.TestCase):
    def test_server_answers_over_tcp(self):
        try:
            server = make_server(make_bot(), "127.0.0.1", 0)
        except OSError as exc:  # e.g. a sandbox that forbids opening sockets
            self.skipTest(f"cannot open a local TCP socket in this environment: {exc}")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never route localhost via a proxy
            with opener.open(base + "/api/health", timeout=10) as r:
                self.assertEqual(json.loads(r.read()), {"status": "ok"})
            req = urllib.request.Request(base + "/api/chat", method="POST",
                                         data=json.dumps({"session_id": "tcp", "message": "I earn 80k a month, need 6 lakh for 4 years"}).encode(),
                                         headers={"Content-Type": "application/json"})
            with opener.open(req, timeout=10) as r:
                self.assertIn("₹15,653", json.loads(r.read())["reply"])
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                opener.open(base + "/missing", timeout=10)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()


def run_cli(lines, *args, env_extra=None):
    env = dict(os.environ, **(env_extra or {}))
    env.pop("LOAN_ASSISTANT_FAULTS", None)
    return subprocess.run([sys.executable, "-m", "loan_assistant", "--no-banner", *args], input="\n".join(lines) + "\n",
                          capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=120, env=env)


class CliTests(unittest.TestCase):
    def test_piped_conversation_is_echoed_like_a_transcript(self):
        proc = run_cli(["I earn 80,000 a month and need a 6 lakh loan for 4 years", "make it 15 lakh instead", "/quit"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        for needle in ["you> I earn 80,000", "bot> Got it", "Monthly EMI : ₹15,653", "ELIGIBLE ✓",
                       "Updated loan amount: ₹6,00,000 → ₹15,00,000.", "NOT ELIGIBLE ✗", "₹12,26,000"]:
            self.assertIn(needle, proc.stdout)

    def test_trace_flag_shows_nlu_and_tool_calls(self):
        out = run_cli(["I earn 80k a month, need 6 lakh for 4 years"], "--trace").stdout
        for needle in ["[nlu ] acts=[provide_details]", "[tool] lookup_interest_rate(tenure_months=48)", "[tool] check_eligibility(", "[state] stage=QUOTED"]:
            self.assertIn(needle, out)

    def test_fail_flag_simulates_an_outage(self):
        out = run_cli(["I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes", "retry"], "--fail", "submit_application:1").stdout
        self.assertIn("I couldn't submit the application", out)
        self.assertIn("Nothing was saved", out)
        self.assertIn("Application ID : LN-100004", out)

    def test_state_and_tools_commands(self):
        out = run_cli(["I need a loan", "/state", "/tools"]).stdout
        self.assertIn('"stage": "COLLECTING"', out)
        self.assertIn('"name": "submit_application"', out)

    def test_script_file_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chat.txt"
            path.write_text("I earn 90k a month. I need 8 lakh for 5 years\nsubmit\nyes\n", encoding="utf-8")
            proc = subprocess.run([sys.executable, "-m", "loan_assistant", "--no-banner", "--script", str(path)],
                                  capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Application ID : LN-100004", proc.stdout)

    def test_does_not_crash_on_a_non_utf8_terminal(self):
        typed = "I earn ₹90,000 a month. I need ₹8,00,000 for 5 years\n".encode("utf-8")  # the user types a rupee sign too
        proc = subprocess.run([sys.executable, "-m", "loan_assistant", "--no-banner"], input=typed,
                              capture_output=True, cwd=str(ROOT), timeout=120, env=dict(os.environ, PYTHONIOENCODING="ascii"))
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertIn("₹17,998", proc.stdout.decode("utf-8"))

    def test_database_file_keeps_applications_between_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "loans.db")
            run_cli(["I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes"], "--db", db)
            out = run_cli(["status LN-100004"], "--db", db).stdout
        self.assertIn("Application LN-100004 was found", out)
        self.assertIn("₹17,998", out)


class ConfigTests(unittest.TestCase):
    def test_parse_faults(self):
        self.assertEqual(parse_faults("submit_application:1, lookup_interest_rate:2,search_policy"),
                         {"submit_application": 1, "lookup_interest_rate": 2, "search_policy": 1})
        self.assertEqual(parse_faults(None), {})
        self.assertEqual(parse_faults(""), {})

    def test_env_file_never_overrides_the_real_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("# comment\nLOAN_ASSISTANT_PORT=9001\nLOAN_ASSISTANT_HOST='0.0.0.0'\nLOAN_ASSISTANT_DB=\n\n", encoding="utf-8")
            old = {k: os.environ.pop(k, None) for k in ("LOAN_ASSISTANT_PORT", "LOAN_ASSISTANT_HOST", "LOAN_ASSISTANT_DB")}
            try:
                os.environ["LOAN_ASSISTANT_HOST"] = "127.0.0.1"
                load_env_file(str(path))
                self.assertEqual(os.environ["LOAN_ASSISTANT_PORT"], "9001")
                self.assertEqual(os.environ["LOAN_ASSISTANT_HOST"], "127.0.0.1")  # the real env wins
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None)
                    if v is not None:
                        os.environ[k] = v

    def test_defaults(self):
        old = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("LOAN_ASSISTANT_")}
        cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)  # no .env here
                s = settings_from_env()
            self.assertEqual((s.db_path, s.sessions_dir, s.faults, s.host, s.port), (":memory:", None, {}, "127.0.0.1", 8000))
        finally:
            os.chdir(cwd)
            os.environ.update(old)


if __name__ == "__main__":
    unittest.main()
