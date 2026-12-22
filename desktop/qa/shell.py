"""A shell on a pseudo-terminal behind pipes: the Tauri side of a terminal, for the browser QA.
stdin takes one JSON message per line, stdout gives base64 lines, and the exit ends it."""

import base64
import fcntl
import json
import os
import pty
import select
import signal
import struct
import sys
import termios

pid, master = pty.fork()
if pid == 0:
    os.chdir(sys.argv[1])
    os.environ |= {"TERM": "xterm-256color", "PS1": "$ "}
    os.execv("/bin/sh", ["/bin/sh"])
rest = b""
while True:
    ready = select.select([master, sys.stdin.fileno()], [], [])[0]
    if master in ready:
        try:
            data = os.read(master, 4096)
        except OSError:
            data = b""
        if not data:
            sys.exit()
        print(base64.b64encode(data).decode(), flush=True)
    if sys.stdin.fileno() not in ready:
        continue
    read = os.read(sys.stdin.fileno(), 65536)
    *lines, rest = (rest + (read or b'{"close": true}\n')).split(b"\n")
    for message in map(json.loads, lines):
        if "data" in message:
            os.write(master, message["data"].encode())
        elif "busy" in message:
            print("busy" if os.tcgetpgrp(master) != pid else "idle", flush=True)
        elif "cols" in message:
            size = struct.pack("HHHH", message["rows"], message["cols"], 0, 0)
            fcntl.ioctl(master, termios.TIOCSWINSZ, size)
        else:
            os.kill(pid, signal.SIGKILL)
