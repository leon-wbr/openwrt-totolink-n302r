# SPDX-License-Identifier: GPL-2.0-only
import socket, sys, time

# usage: serial.py SOCK PUBKEYFILE -- waits for the shell, installs the ssh key
sock, keyfile = sys.argv[1], sys.argv[2]
key = open(keyfile).read().strip()
s = socket.socket(socket.AF_UNIX)
s.connect(sock)
s.settimeout(1)
buf = b""
deadline = time.time() + 180
while time.time() < deadline:
    s.sendall(b"\r")
    try:
        buf += s.recv(65536)
    except socket.timeout:
        pass
    if b"root@OpenWrt" in buf:
        break
    time.sleep(2)
else:
    sys.exit("no shell prompt")
time.sleep(5)
s.sendall(f"echo '{key}' > /etc/dropbear/authorized_keys; chmod 600 /etc/dropbear/authorized_keys; echo KEY-OK\r".encode())
buf = b""
deadline = time.time() + 20
while time.time() < deadline and b"KEY-OK\r\n" not in buf.replace(b"echo KEY-OK", b""):
    try:
        buf += s.recv(65536)
    except socket.timeout:
        pass
print("key installed")
