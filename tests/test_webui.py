# SPDX-License-Identifier: GPL-2.0-only
"""webui login and System Command against a fake boa that copies the stock firmware's forms and quirks."""
import contextlib
import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import webui  # noqa: E402

USER, PW = "installer", "p&ss=w rd"
SECURITY = f'''echo "security $1 $2 $3" >> "$FAKE/log"
[ "$3" = tt-n302r-web ] || exit 44
echo 'keychain: "/fake.keychain-db"'
echo '    "acct"<blob>="{USER}"'
echo 'password: "{PW}"' >&2'''


class FakeBoa:
    """Login per client IP, NUL-padded Content-Length on errors, formSysCmd + syscmd.htm."""

    def __init__(self, scratch):
        self.scratch = str(scratch)
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port, self.authed, self.cmds, self.log = self.srv.getsockname()[1], set(), [], ""
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, addr = self.srv.accept()
            except OSError:
                return
            with c:
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = c.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if not data:
                    continue
                head, _, body = data.partition(b"\r\n\r\n")
                n = int((b"\r\n" + head).lower().split(b"content-length: ")[-1].split(b"\r\n")[0] or 0) if b"Content-Length" in head else 0
                while len(body) < n:
                    body += c.recv(65536)
                c.sendall(self.handle(head.split(b" ")[0:2], body, addr[0]))

    def handle(self, req, body, ip):
        method, path = (x.decode() for x in req)
        form = parse_qs(body.decode("latin-1")) if b"form-data" not in body[:200] else {}
        if path == "/boafrm/formLogin":
            if form.get("username") == [USER] and form.get("userpass") == [PW]:
                self.authed.add(ip)
                return b"HTTP/1.0 200 OK\r\nContent-Length: 0\r\n\r\n"
            msg = b"ERROR: Username error."
            return b"HTTP/1.0 200 OK\r\nContent-Length: 22" + b"\0" * 22 + b"\r\n\r\n" + msg
        if ip not in self.authed:
            return b"HTTP/1.0 302 Redirect\r\nLocation: /login.htm\r\n\r\n<H1>302 Redirect</H1>"
        if path == "/boafrm/formSysCmd":
            cmd = form["sysCmd"][0]
            self.cmds.append(cmd)
            line = f"{cmd} 2>&1 > /tmp/syscmd.log"[:99].replace("/tmp/", self.scratch + "/")  # boa's snprintf(buf, 100, …)
            subprocess.run(["/bin/sh", "-c", line], cwd=self.scratch, timeout=30, capture_output=True)
            log = Path(self.scratch) / "syscmd.log"
            self.log = log.read_text() if log.exists() else ""
            return b"HTTP/1.0 302 Redirect\r\nLocation: /syscmd.htm\r\n\r\n"
        if path == "/syscmd.htm":
            page = f'<form><textarea rows="30" name="msg" cols="90" wrap="virtual">{self.log.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")}</textarea>'
            return b"HTTP/1.0 200 OK\r\n\r\n" + page.encode()
        return b"HTTP/1.0 404 Not Found\r\n\r\n"

    def close(self):
        self.srv.close()


class Web(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="webui-test-"))
        self.fake = self.tmp / "fakebin"
        self.fake.mkdir()
        self.write_security(SECURITY)
        self.saved = dict(os.environ)
        os.environ.update(PATH=f"{self.fake}:/usr/bin:/bin", FAKE=str(self.fake))
        self.assertEqual(shutil.which("security"), str(self.fake / "security"), "fake security must come first")
        self.boa = FakeBoa(self.tmp)

    def tearDown(self):
        self.boa.close()
        os.environ.clear()
        os.environ.update(self.saved)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_security(self, body):
        (self.fake / "security").write_text("#!/bin/sh\n" + body + "\n")
        (self.fake / "security").chmod(0o755)

    def test_login_then_syscmd_returns_the_unescaped_log(self):
        webui.login("127.0.0.1", self.boa.port)
        self.assertEqual(webui.syscmd("127.0.0.1", self.boa.port, 'echo "a & <b>"'), "a & <b>\n")
        with self.assertRaisesRegex(webui.WebError, "cut this 77-character"):
            webui.syscmd("127.0.0.1", self.boa.port, "echo " + "x" * 72)

    def test_wrong_password_shows_boas_error_despite_the_nul_header(self):
        self.write_security(SECURITY.replace(PW, "wrong"))
        with self.assertRaisesRegex(webui.WebError, "Username error"):
            webui.login("127.0.0.1", self.boa.port)

    def test_credentials_never_reach_output_or_logs(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            webui.login("127.0.0.1", self.boa.port)
            out = webui.syscmd("127.0.0.1", self.boa.port, "echo up")
        self.assertEqual(out, "up\n")
        for text in (buf.getvalue(), (self.fake / "log").read_text(), self.boa.log):
            self.assertNotIn(PW, text)


if __name__ == "__main__":
    unittest.main()
