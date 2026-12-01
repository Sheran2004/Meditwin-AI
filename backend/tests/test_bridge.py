"""The lab-side analyser bridge: framing, checksums, durable spool, retries, privacy and the network servers."""
import importlib.util
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("bridge", Path(__file__).resolve().parents[2] / "integrations" / "analyser-bridge" / "bridge.py")
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)

HL7 = "MSH|^~\\&|HEMA|LAB|MT|MT|20261110||ORU^R01|CTRL42|P|2.3\rPID|1||MRN1||SECRET^NAME\rOBR|1||LAB-1-0001|CBC\rOBX|1|NM|HGB^Hb||6.5|g/dL|||||F\r"


def frame(n: int, text: str, last=True) -> bytes:
    body = str(n).encode() + text.encode() + bytes([bridge.ETX if last else bridge.ETB])
    return bytes([bridge.STX]) + body + bridge.checksum(body) + b"\r\n"


def test_mllp_framing_partial_and_multiple_messages():
    buf = bytearray(b"junk\x0bONE\x1c\rTWO-STARTS")
    assert bridge.split_mllp(buf) == ["ONE"] and bytes(buf) == b""                              # leading junk and a start-less tail are dropped
    buf = bytearray(b"\x0bMSH|a\x1c\r\x0bMSH|b\x1c\r\x0bMSH|c")
    assert bridge.split_mllp(buf) == ["MSH|a", "MSH|b"] and bytes(buf) == b"\x0bMSH|c"          # the unfinished one waits for more bytes
    buf += b"\x1c\r"
    assert bridge.split_mllp(buf) == ["MSH|c"] and len(buf) == 0


def test_hl7_ack_quotes_the_control_id_and_privacy_strip():
    ack = bridge.make_ack(HL7).decode()
    assert ack.startswith("\x0bMSH|") and "MSA|AA|CTRL42" in ack and ack.endswith("\x1c\r") and "ACK^R01" in ack
    assert "MSA|AE|CTRL42" in bridge.make_ack(HL7, accept=False).decode()
    clean = bridge.strip_hl7(HL7)
    assert "SECRET" not in clean and "PID" not in clean and "OBX|1" in clean


def test_astm_session_handshake_checksum_duplicates_and_multi_frame():
    s = bridge.AstmSession()
    assert s.feed(bytes([bridge.ENQ])) == bytes([bridge.ACK])
    f1 = frame(1, "H|\\^&|||Chem\rP|1||PAT1||DOE^JOHN\rO|1|LAB-1-0002||^^^KFT|R\r", last=False)
    bad = bytearray(f1)
    bad[-4] ^= 0x01                                                                              # damage a checksum digit
    assert s.feed(bytes(bad)) == bytes([bridge.NAK])
    assert s.feed(f1) == bytes([bridge.ACK])
    assert s.feed(f1) == bytes([bridge.ACK]) and s.text.count("O|1|LAB-1-0002") == 1             # a repeat after a lost ACK is not stored twice
    assert s.feed(frame(3, "R|1|^^^CREAT|1.9|mg/dL||||F\r")) == bytes([bridge.NAK])               # wrong frame number
    assert s.feed(frame(2, "R|1|^^^CREAT|1.9|mg/dL||||F\rL|1|N\r")) == bytes([bridge.ACK])
    assert s.feed(bytes([bridge.EOT])) == b"" and len(s.messages) == 1
    m = s.messages[0]
    assert m.startswith("H|") and "O|1|LAB-1-0002" in m and "R|1|^^^CREAT" in m and "DOE" not in m and m.endswith("L|1|N\r")


def test_astm_session_with_two_orders_sends_two_messages():
    text = "H|\\^&|||Chem\rP|1||A\rO|1|S-1||^^^X\rR|1|^^^A|1|u||||F\rP|2||B\rO|2|S-2||^^^X\rR|1|^^^B|2|u||||F\rL|1|N\r"
    msgs = bridge.split_astm_session(text)
    assert len(msgs) == 2 and "S-1" in msgs[0] and "S-2" not in msgs[0] and "S-2" in msgs[1] and all(m.startswith("H|") for m in msgs)
    assert bridge.split_astm_session("no header here") == []


def test_spool_is_durable_ordered_and_rejects(tmp_path):
    sp = bridge.Spool(str(tmp_path / "spool"))
    a, b = sp.put("hl7", "one"), sp.put("astm", "two")
    assert [p.name for p in sp.pending()] == sorted([a.name, b.name]) and not list(sp.pending_dir.glob("*.tmp"))
    assert json.loads(a.read_text()) == {"protocol": "hl7", "message": "one"}
    sp.reject(a, "bad")
    assert len(sp.pending()) == 1 and (sp.rejected_dir / (a.name + ".why.txt")).read_text() == "bad"


class _Api(BaseHTTPRequestHandler):
    codes: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.headers.get("X-Instrument-Key"), body["message"]))
        code = type(self).codes.pop(0) if type(self).codes else 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


@pytest.fixture()
def api():
    _Api.codes, _Api.seen = [], []
    srv = HTTPServer(("127.0.0.1", 0), _Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/api/v1", _Api
    srv.shutdown()


def test_forwarder_retries_rejects_and_keeps_messages_when_the_key_is_refused(tmp_path, api):
    url, h = api
    sp = bridge.Spool(str(tmp_path))
    with pytest.raises(SystemExit):
        bridge.Forwarder(sp, "http://example.com/api/v1", "mti_k")                                      # plain http is refused
    f = bridge.Forwarder(sp, url, "mti_key", insecure_http=True)
    sp.put("hl7", "m1")
    h.codes = [500]
    assert f.drain_once() == 0 and len(sp.pending()) == 1                                              # server error: kept for retry
    assert f.drain_once() == 1 and not sp.pending() and h.seen[-1] == ("mti_key", "m1")
    sp.put("hl7", "bad")
    h.codes = [422]
    f.drain_once()
    assert not sp.pending() and len(list(sp.rejected_dir.glob("*.json"))) == 1                         # refused as malformed: not retried forever
    sp.put("hl7", "m2")
    h.codes = [401]
    assert f.drain_once() == 0 and f.key_rejected and len(sp.pending()) == 1                           # a refused key must never discard results
    sp.put("hl7", "m3")
    h.codes = [200, 200]
    assert f.drain_once() == 2 and [m for _, m in h.seen[-2:]] == ["m2", "m3"]                         # and order is kept


def test_hl7_server_saves_before_it_acknowledges_and_strips_patient_data(tmp_path):
    sp = bridge.Spool(str(tmp_path))
    srv = bridge.make_hl7_server("127.0.0.1", 0, sp)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
        c.sendall(b"\x0b" + HL7.encode() + b"\x1c\r")
        ack = c.recv(4096).decode()
        assert "MSA|AA|CTRL42" in ack
        saved = [json.loads(p.read_text()) for p in sp.pending()]                                      # already on disk when the ACK arrived
        assert len(saved) == 1 and saved[0]["protocol"] == "hl7" and "OBX|1" in saved[0]["message"] and "SECRET" not in saved[0]["message"]
        c.close()
    finally:
        srv.shutdown()


def test_astm_tcp_server_end_to_end(tmp_path):
    sp = bridge.Spool(str(tmp_path))
    srv = bridge.make_astm_server("127.0.0.1", 0, sp)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
        c.sendall(bytes([bridge.ENQ]))
        assert c.recv(1) == bytes([bridge.ACK])
        c.sendall(frame(1, "H|\\^&|||Chem\rP|1||PAT\rO|1|LAB-1-0009||^^^KFT\rR|1|^^^CREAT|1.1|mg/dL||||F\rL|1|N\r"))
        assert c.recv(1) == bytes([bridge.ACK])
        c.sendall(bytes([bridge.EOT]))
        for _ in range(50):
            if sp.pending():
                break
            time.sleep(0.05)
        saved = json.loads(sp.pending()[0].read_text())
        assert saved["protocol"] == "astm" and "LAB-1-0009" in saved["message"] and "PAT" not in saved["message"]
        c.close()
    finally:
        srv.shutdown()


def test_only_listed_analysers_may_connect(tmp_path):
    assert bridge.allowed("192.168.1.50", ["192.168.1.50"]) and not bridge.allowed("10.0.0.9", ["192.168.1.50"]) and bridge.allowed("10.0.0.9", None)
    sp = bridge.Spool(str(tmp_path))
    srv = bridge.make_hl7_server("127.0.0.1", 0, sp, allow=["192.168.1.50"])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5)
        c.sendall(b"\x0b" + HL7.encode() + b"\x1c\r")
        assert c.recv(4096) == b"" and not sp.pending()                                               # closed without an answer, nothing saved
        c.close()
    finally:
        srv.shutdown()
