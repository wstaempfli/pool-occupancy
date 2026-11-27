#!/usr/bin/env python3
"""Log the live visitor counts of Zurich's pools, mainly Hallenbad City and Bläsi.

The occupancy widget on stadt-zuerich.ch reads a public WebSocket feed: you
connect to wss://badi-public.crowdmonitor.ch:9591/api, send "all", and it
returns a JSON list with {"uid", "name", "currentfill", "maxspace", "freespace"}
for every pool it covers: about 30, Zurich's indoor pools, summer pools and lake
and river baths plus a few elsewhere in Switzerland. Each run of this script
takes one sample and appends one CSV row for every one of them to
data/occupancy.csv (one request returns them all anyway). It uses only the
Python standard library.

It runs in two places, each writing its own file:
- on the Mac, launchd runs it every 5 minutes (local.pool-occupancy.plist);
- a copy in the GitHub repo pool-occupancy runs from GitHub Actions
  (.github/workflows/sample.yml), so sampling goes on while the Mac sleeps.

    python3 collect.py -v       take one sample now and print it
"""
import base64
import csv
import hashlib
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Zurich")
except Exception:  # no tz database: use the Mac's local time zone instead
    TZ = None

# Every pool in the feed is logged. These two are what the report is mainly
# about, so a run says so in the log when one of them is missing from the feed.
MAIN_POOLS = {"SSD-4": "Hallenbad City", "SSD-2": "Hallenbad Bläsi"}
# When launchd runs this (with --agent) after this time, the agent switches
# itself off. Move the date to collect for longer. (The GitHub Actions copy
# ignores this; the workflow has its own STOP_AT.)
STOP_AT = "2026-12-26T00:00"  # Europe/Zurich
LABEL = "local.pool-occupancy"

HOST, PORT, WS_PATH = "badi-public.crowdmonitor.ch", 9591, "/api"
TIMEOUT = 15  # seconds per attempt
RETRY_PAUSES = (0, 10, 30)  # after waking from sleep, Wi-Fi needs a moment

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "data" / "occupancy.csv"
FIELDS = ["timestamp", "uid", "pool", "people", "capacity", "free"]
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def now():
    return datetime.now(TZ) if TZ else datetime.now().astimezone()


def log(msg):
    print(f"{now().isoformat(timespec='seconds')} {msg}", file=sys.stderr, flush=True)


# --- minimal WebSocket client (RFC 6455): enough for one request/response ---

class _Reader:
    def __init__(self, sock, initial=b""):
        self.sock, self.buf = sock, bytearray(initial)

    def read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("connection closed by server")
            self.buf += chunk
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


def _send_frame(sock, opcode, payload=b""):
    head = bytearray([0x80 | opcode])  # FIN + opcode
    n = len(payload)
    if n < 126:
        head.append(0x80 | n)  # client frames must be masked
    elif n < 1 << 16:
        head.append(0x80 | 126)
        head += struct.pack("!H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack("!Q", n)
    mask = os.urandom(4)
    sock.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def _read_frame(reader):
    b1, b2 = reader.read(2)
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack("!H", reader.read(2))[0]
    elif n == 127:
        n = struct.unpack("!Q", reader.read(8))[0]
    mask = reader.read(4) if b2 & 0x80 else None
    payload = reader.read(n)
    if mask:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bool(b1 & 0x80), b1 & 0x0F, payload


def fetch_feed():
    """Return the feed's JSON list (one dict per pool)."""
    raw = socket.create_connection((HOST, PORT), timeout=TIMEOUT)
    sock = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((
            f"GET {WS_PATH} HTTP/1.1\r\n"
            f"Host: {HOST}:{PORT}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "User-Agent: pool-occupancy-logger (one sample per 5 min)\r\n"
            "\r\n"
        ).encode())

        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk or len(buf) > 65536:
                raise ConnectionError("bad WebSocket handshake")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
            raise ConnectionError(f"handshake refused: {lines[0]!r}")
        headers = {k.strip().lower(): v.strip()
                   for k, _, v in (line.partition(":") for line in lines[1:])}
        expected = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        if headers.get("sec-websocket-accept") != expected:
            raise ConnectionError("bad Sec-WebSocket-Accept")

        reader = _Reader(sock, rest)
        time.sleep(0.5)  # the city's own page waits 500 ms before asking
        _send_frame(sock, 0x1, b"all")

        deadline = time.monotonic() + TIMEOUT
        parts, msg_op = [], None
        while time.monotonic() < deadline:
            fin, op, payload = _read_frame(reader)
            if op == 0x9:  # ping
                _send_frame(sock, 0xA, payload)
                continue
            if op == 0x8:
                raise ConnectionError("server closed the WebSocket")
            if op in (0x1, 0x2):
                parts, msg_op = [payload], op
            elif op == 0x0 and msg_op is not None:
                parts.append(payload)
            if fin and msg_op is not None:
                text = b"".join(parts).decode("utf-8")
                parts, msg_op = [], None
                if text.strip():
                    data = json.loads(text)
                    if isinstance(data, list):
                        try:
                            _send_frame(sock, 0x8, struct.pack("!H", 1000))
                        except OSError:
                            pass
                        return data
        raise TimeoutError("no data from feed")
    finally:
        sock.close()


# --- sampling -------------------------------------------------------------

def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return ""


def take_sample():
    feed = fetch_feed()
    ts = now().isoformat(timespec="seconds")
    rows = sorted(({
        "timestamp": ts,
        "uid": str(e["uid"]),
        "pool": e.get("name", ""),
        "people": _int(e.get("currentfill")),
        "capacity": _int(e.get("maxspace")),
        "free": _int(e.get("freespace")),
    } for e in feed if isinstance(e, dict) and e.get("uid") is not None),
        key=lambda r: r["uid"])
    if not rows:
        raise ValueError("the feed listed no pools")
    have = {r["uid"] for r in rows}
    for uid, name in MAIN_POOLS.items():
        if uid not in have:
            log(f"warning: {name} ({uid}) not in feed")
    return rows


def append(rows):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    new_file = not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerows(rows)


def stop_agent():
    target = f"gui/{os.getuid()}/{LABEL}"
    log(f"collection period ended ({STOP_AT}); switching off launchd agent {LABEL}")
    subprocess.run(["/bin/launchctl", "disable", target], check=False)
    subprocess.run(["/bin/launchctl", "bootout", target], check=False)  # ends this process


def main():
    if "--agent" in sys.argv:
        stop_at = datetime.fromisoformat(STOP_AT)
        stop_at = stop_at.replace(tzinfo=TZ) if TZ else stop_at.astimezone()
        if now() >= stop_at:
            stop_agent()
            return 0

    error = None
    for pause in RETRY_PAUSES:
        time.sleep(pause)
        try:
            rows = take_sample()
            break
        except (OSError, ValueError) as e:  # network, TLS, timeout, bad JSON
            error = e
    else:
        log(f"error: no sample after {len(RETRY_PAUSES)} attempts: {error!r}")
        return 1

    append(rows)
    if "-v" in sys.argv:
        for r in rows:
            print(f"{r['timestamp']}  {r['pool']:<34} {r['people']:>5} / {r['capacity']} people")
    return 0


if __name__ == "__main__":
    sys.exit(main())
