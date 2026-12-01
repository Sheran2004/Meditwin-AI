#!/usr/bin/env python3
"""
MediTwin analyser bridge. Runs on a PC in the lab, next to the analyser.

    analyser --(HL7 over MLLP, ASTM over TCP, or ASTM over a serial cable)--> this bridge --(HTTPS + instrument key)--> MediTwin

What it does for safety:
  * It replies to the analyser only AFTER the message is safely written to disk (the "spool"), so a power cut or lost internet never loses a result.
  * It removes patient segments (PID/PV1 in HL7, P records in ASTM) before saving or sending: only the sample number and the numbers leave the lab.
  * It keeps retrying until MediTwin accepts the message. A message that MediTwin refuses as malformed is moved to spool/rejected.
  * It accepts connections only from the analyser addresses you list (--allow), and never logs message contents.

Only the Python standard library is needed (pyserial only for a serial cable).
Usage:  python bridge.py --api-url https://api.yourlab.in/api/v1 --key-file instrument.key --spool spool --hl7-port 2575 --allow 192.168.1.50
"""
import argparse
import json
import logging
import os
import socket
import socketserver
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

STX, ETX, EOT, ENQ, ACK, NAK, ETB, CR, LF = 0x02, 0x03, 0x04, 0x05, 0x06, 0x15, 0x17, 0x0D, 0x0A
VT, FS = 0x0B, 0x1C
log = logging.getLogger("bridge")
HL7_DROP = ("PID", "PV1", "NK1", "IN1", "GT1")


# ---------------- HL7 over MLLP ----------------

def split_mllp(buf: bytearray) -> list[str]:
    """Removes every complete <VT>message<FS><CR> from buf and returns the messages. An incomplete tail stays in buf."""
    out = []
    while True:
        start = buf.find(bytes([VT]))
        if start < 0:
            buf.clear()
            return out
        end = buf.find(bytes([FS, CR]), start)
        if end < 0:
            del buf[:start]
            return out
        out.append(bytes(buf[start + 1:end]).decode("utf-8", "replace"))
        del buf[:end + 2]


def make_ack(message: str, accept: bool = True) -> bytes:
    """An HL7 ACK that quotes the control id of the message it answers (AA = accepted, AE = error: please resend)."""
    first = message.replace("\n", "\r").split("\r")[0].split("|")
    control_id = first[9] if len(first) > 9 else ""
    app, fac = (first[4] if len(first) > 4 else ""), (first[5] if len(first) > 5 else "")
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    body = f"MSH|^~\\&|MEDITWIN|BRIDGE|{app}|{fac}|{ts}||ACK^R01|{uuid.uuid4().hex[:10]}|P|2.3\rMSA|{'AA' if accept else 'AE'}|{control_id}\r"
    return bytes([VT]) + body.encode() + bytes([FS, CR])


def strip_hl7(message: str) -> str:
    segs = message.replace("\r\n", "\r").replace("\n", "\r").split("\r")
    return "\r".join(s for s in segs if s.strip() and not s.startswith(HL7_DROP))


# ---------------- ASTM E1381 (transport) and E1394 (records) ----------------

def checksum(data: bytes) -> bytes:
    return b"%02X" % (sum(data) % 256)


class AstmSession:
    """Transport-agnostic ASTM receiver. feed() takes bytes from the analyser and returns the bytes to send back (ACK or NAK)."""

    def __init__(self):
        self.reset()
        self.messages: list[str] = []

    def reset(self):
        self.receiving, self.expected, self.last_fn = False, 1, None
        self.frame: bytearray | None = None
        self.text = ""

    def feed(self, data: bytes) -> bytes:
        reply = bytearray()
        for b in data:
            if self.frame is not None:
                self.frame.append(b)
                if b == LF and len(self.frame) >= 6 and self.frame[-2] == CR:
                    reply += self._frame_done(bytes(self.frame))
                    self.frame = None
            elif b == ENQ:
                self.reset()
                self.receiving = True
                reply.append(ACK)
            elif b == STX and self.receiving:
                self.frame = bytearray()
            elif b == EOT:
                if self.text.strip():
                    self.messages += split_astm_session(self.text)
                self.reset()
        return bytes(reply)

    def _frame_done(self, frame: bytes) -> bytes:
        end = max(frame.rfind(bytes([ETX])), frame.rfind(bytes([ETB])))
        if end < 1 or len(frame) < end + 3:
            return bytes([NAK])
        if checksum(frame[:end + 1]) != frame[end + 1:end + 3].upper():
            return bytes([NAK])                                      # damaged in transit: the analyser sends the frame again
        if frame[0:1] != str(self.expected).encode():
            if self.last_fn is not None and frame[0:1] == str(self.last_fn).encode():
                return bytes([ACK])                                  # a repeat of a frame we already took (our ACK was lost)
            return bytes([NAK])
        text = frame[1:end].decode("utf-8", "replace")
        self.text += text
        self.last_fn, self.expected = self.expected, (self.expected + 1) % 8
        return bytes([ACK])


def strip_astm(records: list[str]) -> list[str]:
    return [r for r in records if not r.startswith("P")]


def split_astm_session(text: str) -> list[str]:
    """One ASTM session may carry several orders. Each order is sent on its own, with the header, so every message has one sample number."""
    recs = [r.strip("\x00 \n") for r in text.replace("\r\n", "\r").replace("\n", "\r").split("\r") if r.strip("\x00 \n")]
    header = next((r for r in recs if r.startswith("H")), None)
    if header is None:
        return []
    groups, current = [], None
    for r in recs:
        if r.startswith("O"):
            current = [r]
            groups.append(current)
        elif r.startswith(("R", "C", "M")) and current is not None:
            current.append(r)
    out = []
    for g in groups:
        out.append("\r".join([header, *strip_astm(g), "L|1|N"]) + "\r")
    return out


# ---------------- spool and forwarder ----------------

class Spool:
    def __init__(self, path: str):
        self.root = Path(path)
        self.pending_dir, self.rejected_dir = self.root / "pending", self.root / "rejected"
        for d in (self.pending_dir, self.rejected_dir):
            d.mkdir(parents=True, exist_ok=True)

    def put(self, protocol: str, message: str) -> Path:
        """Writes the message durably (flushed to disk, then renamed into place) before anyone is told it was received."""
        name = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.json"
        tmp, final = self.pending_dir / (name + ".tmp"), self.pending_dir / name
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"protocol": protocol, "message": message}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, final)
        return final

    def pending(self) -> list[Path]:
        return sorted(self.pending_dir.glob("*.json"))

    def reject(self, path: Path, why: str):
        (self.rejected_dir / (path.name + ".why.txt")).write_text(why, encoding="utf-8")
        os.replace(path, self.rejected_dir / path.name)


class Forwarder(threading.Thread):
    def __init__(self, spool: Spool, api_url: str, key: str, insecure_http: bool = False):
        super().__init__(daemon=True)
        self.spool, self.url, self.key = spool, api_url.rstrip("/") + "/instruments/ingest", key
        if not self.url.startswith("https://") and not insecure_http:
            raise SystemExit("The API address must be https:// (use --allow-insecure-http only for a test on this PC).")
        self.ctx = ssl.create_default_context()
        self.stop_event = threading.Event()
        self.delay = 2.0
        self.key_rejected = False

    def post(self, message: str) -> int:
        req = urllib.request.Request(self.url, data=json.dumps({"message": message}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Instrument-Key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=20, context=self.ctx) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError):
            return 0

    def drain_once(self) -> int:
        """Tries every waiting message once. Returns how many were delivered."""
        sent = 0
        for path in self.spool.pending():
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.spool.reject(path, "unreadable file")
                continue
            code = self.post(item["message"])
            if 200 <= code < 300:
                path.unlink(missing_ok=True)
                sent, self.delay, self.key_rejected = sent + 1, 2.0, False
            elif code in (401, 403):
                self.key_rejected = True
                log.error("MediTwin rejected the instrument key (HTTP %s). Messages are kept. Check the key or ask the administrator for a new one.", code)
                break
            elif code in (400, 413, 422):
                self.spool.reject(path, f"MediTwin refused this message (HTTP {code}); it will not be retried")
                log.error("A message was refused (HTTP %s) and moved to spool/rejected.", code)
            else:
                log.warning("Could not deliver (%s). Will retry. %d message(s) waiting.", code or "no connection", len(self.spool.pending()))
                break
        return sent

    def run(self):
        while not self.stop_event.is_set():
            if self.drain_once() == 0 and self.spool.pending():
                self.stop_event.wait(self.delay)
                self.delay = min(self.delay * 2, 60.0)
            else:
                self.stop_event.wait(1.0)


# ---------------- network servers ----------------

def allowed(peer: str, allow: list[str] | None) -> bool:
    return not allow or peer in allow


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def make_hl7_server(host: str, port: int, spool: Spool, allow: list[str] | None = None) -> socketserver.ThreadingTCPServer:
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            if not allowed(self.client_address[0], allow):
                log.warning("Refused a connection from %s (not in --allow).", self.client_address[0])
                return
            buf = bytearray()
            self.request.settimeout(300)
            while True:
                try:
                    chunk = self.request.recv(65536)
                except (socket.timeout, OSError):
                    return
                if not chunk:
                    return
                buf += chunk
                if len(buf) > 5_000_000:
                    return
                for msg in split_mllp(buf):
                    try:
                        spool.put("hl7", strip_hl7(msg))
                        self.request.sendall(make_ack(msg, True))
                    except OSError:
                        log.exception("Could not save a message; asking the analyser to resend.")
                        try:
                            self.request.sendall(make_ack(msg, False))
                        except OSError:
                            return
    return _Server((host, port), Handler)


def make_astm_server(host: str, port: int, spool: Spool, allow: list[str] | None = None) -> socketserver.ThreadingTCPServer:
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            if not allowed(self.client_address[0], allow):
                log.warning("Refused a connection from %s (not in --allow).", self.client_address[0])
                return
            session = AstmSession()
            self.request.settimeout(300)
            while True:
                try:
                    chunk = self.request.recv(4096)
                except (socket.timeout, OSError):
                    return
                if not chunk:
                    return
                reply = session.feed(chunk)
                while session.messages:
                    spool.put("astm", session.messages.pop(0))
                if reply:
                    try:
                        self.request.sendall(reply)
                    except OSError:
                        return
    return _Server((host, port), Handler)


def serve_serial(port: str, baud: int, spool: Spool):
    """ASTM over an RS-232 cable. Needs `pip install pyserial`. Not exercised without a real analyser: test it with yours before relying on it."""
    import serial  # type: ignore
    ser = serial.Serial(port, baud, timeout=1)
    session = AstmSession()
    log.info("Listening on serial port %s at %s baud.", port, baud)
    while True:
        data = ser.read(max(1, ser.in_waiting))
        if data:
            reply = session.feed(data)
            while session.messages:
                spool.put("astm", session.messages.pop(0))
            if reply:
                ser.write(reply)


# ---------------- command line ----------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="MediTwin analyser bridge")
    ap.add_argument("--api-url", required=True, help="for example https://api.yourlab.in/api/v1")
    ap.add_argument("--key-file", help="file holding the instrument key (or set the INSTRUMENT_KEY environment variable)")
    ap.add_argument("--spool", default="spool")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--hl7-port", type=int, help="listen for HL7 over MLLP on this port")
    ap.add_argument("--astm-port", type=int, help="listen for ASTM over TCP on this port")
    ap.add_argument("--serial", help="ASTM over a serial port, for example COM3 or /dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--allow", action="append", help="analyser IP address that may connect (repeat for several). Strongly recommended.")
    ap.add_argument("--allow-insecure-http", action="store_true", help="test only: allow an http:// API address")
    ap.add_argument("--selftest", action="store_true", help="check the connection and key, then exit")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    key = (Path(a.key_file).read_text().strip() if a.key_file else os.environ.get("INSTRUMENT_KEY", "")).strip()
    if not key:
        sys.exit("No instrument key: use --key-file or the INSTRUMENT_KEY environment variable.")
    spool = Spool(a.spool)
    fwd = Forwarder(spool, a.api_url, key, a.allow_insecure_http)
    if a.selftest:
        req = urllib.request.Request(a.api_url.rstrip("/") + "/instruments/ping", headers={"X-Instrument-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=15, context=fwd.ctx) as r:
                print("Connected:", json.loads(r.read()))
                return 0
        except Exception as e:  # noqa: BLE001
            print("Could not connect:", e)
            return 1
    if not (a.hl7_port or a.astm_port or a.serial):
        sys.exit("Choose at least one of --hl7-port, --astm-port, --serial.")
    if not a.allow:
        log.warning("No --allow list: any device on this network can send results. Add --allow <analyser IP>.")
    fwd.start()
    for port, maker in ((a.hl7_port, make_hl7_server), (a.astm_port, make_astm_server)):
        if port:
            srv = maker(a.bind, port, spool, a.allow)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            log.info("Listening for %s on %s:%s", "HL7" if maker is make_hl7_server else "ASTM", a.bind, port)
    if a.serial:
        serve_serial(a.serial, a.baud, spool)
    else:
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    sys.exit(main() or 0)
