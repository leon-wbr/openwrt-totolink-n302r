# SPDX-License-Identifier: GPL-2.0-only
"""The N302R's stock web UI (boa on WEB_PORT): log in, run a System Command, start telnetd.

From the stock firmware (its web pages, util_gw.js, boa): the login is a plain urlencoded POST to
/boafrm/formLogin (username, userpass; no hashing), an empty body means success, and the session is the
client's IP (no cookie). boa pads that reply's Content-Length with NULs, so this speaks raw HTTP/1.0.
/boafrm/formSysCmd runs `snprintf(buf, 100, "%s 2>&1 > /tmp/syscmd.log", sysCmd); system(buf)` (boa 0x4501e8),
so a command over MAX_CMD characters would be cut off, and only the last simple command's stdout reaches the
log; /syscmd.htm shows the log in <textarea name="msg">.
Credentials come from the Keychain item tt-n302r-web and are never printed or logged.
"""
import contextlib
import html
import os
import re
import socket
import subprocess
from urllib.parse import urlencode

KC_WEB = "tt-n302r-web"
MAX_CMD = 100 - 1 - len(" 2>&1 > /tmp/syscmd.log")


class WebError(Exception):
    pass


def credentials():
    r = subprocess.run(["security", "find-generic-password", "-s", KC_WEB, "-g"], capture_output=True, text=True)
    user = re.search(r'"acct"<blob>="(.*)"', r.stdout)
    pw = re.search(r'^password: "(.*)"$', r.stderr, re.M)
    if r.returncode or not user or not pw:
        raise WebError(f"no Keychain item {KC_WEB}: security add-generic-password -s {KC_WEB} -a USERNAME -w")
    return user.group(1), pw.group(1)


def request(host, port, method, path, form=None, timeout=15):
    body = urlencode(form).encode() if form else b""
    head = f"{method} {path} HTTP/1.0\r\nHost: {host}:{port}\r\n"
    if form:
        head += f"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n"
    with socket.create_connection((host, int(port)), timeout=timeout) as s:
        s.sendall(head.encode() + b"\r\n" + body)
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    status = re.match(rb"HTTP/\d\.\d (\d+)", data)
    return (int(status.group(1)) if status else 0), data.partition(b"\r\n\r\n")[2].decode("latin-1")


def upload(host, port, data, filename, timeout=180):
    """POST a firmware file the way upload.htm's form does: multipart, file field `binary`, then submit-url.
    boa checks it (tools/webimg.py), answers, then /bin/fwd writes flash and reboots the box."""
    bnd = "----tt" + "%016x" % int.from_bytes(os.urandom(8), "big")
    body = (f'--{bnd}\r\nContent-Disposition: form-data; name="binary"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + (
            f'\r\n--{bnd}\r\nContent-Disposition: form-data; name="submit-url"\r\n\r\n/upload.htm\r\n--{bnd}--\r\n').encode()
    head = (f"POST /boafrm/formUpload HTTP/1.0\r\nHost: {host}:{port}\r\nContent-Type: multipart/form-data; boundary={bnd}\r\n"
            f"Content-Length: {len(body)}\r\n\r\n").encode()
    with socket.create_connection((host, int(port)), timeout=timeout) as s:
        s.sendall(head + body)
        reply = b""
        with contextlib.suppress(OSError):
            while chunk := s.recv(65536):
                reply += chunk
    status = re.match(rb"HTTP/\d\.\d (\d+)", reply)
    head, _, body = reply.partition(b"\r\n\r\n")
    return (int(status.group(1)) if status else 0), (head + b"\n\n" + body).decode("latin-1")


def login(host, port):
    user, pw = credentials()
    status, body = request(host, port, "POST", "/boafrm/formLogin",
                           {"submit-url": "/login.htm", "userAgent": "tt", "username": user, "userpass": pw})
    if status != 200 or body.strip(" \r\n\0"):
        raise WebError(f"login failed: HTTP {status} {body.strip()[:80]!r}")


def syscmd(host, port, cmd, timeout=15):
    """Run cmd through System Command (needs a login from this IP) and return its output."""
    if len(cmd) > MAX_CMD:
        raise WebError(f"System Command would cut this {len(cmd)}-character command at {MAX_CMD}: {cmd[:40]}…")
    request(host, port, "POST", "/boafrm/formSysCmd",
            {"sysCmdselect": "5", "sysCmdselects": "0", "sysCmd": cmd, "apply": "Apply", "submit-url": "/syscmd.htm"},
            timeout=timeout)
    status, page = request(host, port, "GET", "/syscmd.htm")
    m = re.search(r'<textarea[^>]*name="msg"[^>]*>(.*?)</textarea>', page, re.S)
    if status != 200 or not m:
        raise WebError(f"no System Command page (HTTP {status}); is this IP logged in?")
    return html.unescape(m.group(1))
