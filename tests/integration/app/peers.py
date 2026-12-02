"""Just enough of an MQTT 3.1.1 broker and a WebSocket client to talk to the
firmware (standard library only, loopback only)."""
from __future__ import annotations

import base64
import os
import socket
import struct
import threading
import time


def read_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("peer closed")
        data += chunk
    return data


class Broker(threading.Thread):
    """Accepts the device, records CONNECTs and PUBLISHes (QoS 0), answers pings."""

    def __init__(self, port: int):
        super().__init__(daemon=True)
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", port))
        self.server.listen(1)
        self.connects: list[dict] = []
        self.messages: list[tuple[str, bytes, bool]] = []  # topic, payload, retain
        self.errors: list[str] = []
        self.client: socket.socket | None = None
        self.start()

    def run(self):
        while True:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            self.client = sock
            try:
                self.serve(sock)
            except (ConnectionError, OSError):
                pass
            except Exception as e:  # noqa: BLE001 - surfaced by the test
                self.errors.append(repr(e))
            finally:
                sock.close()

    def serve(self, sock):
        while True:
            head = read_exact(sock, 1)[0]
            length, shift = 0, 0
            while True:
                b = read_exact(sock, 1)[0]
                length |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            body = read_exact(sock, length)
            kind = head >> 4
            if kind == 1:  # CONNECT
                self.connects.append(parse_connect(body))
                sock.sendall(b"\x20\x02\x00\x00")  # CONNACK accepted
            elif kind == 3:  # PUBLISH
                assert (head >> 1) & 3 == 0, "telemetry is QoS 0"
                n = struct.unpack(">H", body[:2])[0]
                self.messages.append((body[2:2 + n].decode(), body[2 + n:], bool(head & 1)))
            elif kind == 12:  # PINGREQ
                sock.sendall(b"\xd0\x00")
            elif kind == 14:  # DISCONNECT
                return

    def drop_client(self):
        assert self.client is not None
        self.client.shutdown(socket.SHUT_RDWR)

    def close(self):
        self.server.close()
        if self.client is not None:
            self.client.close()


def parse_connect(body: bytes) -> dict:
    pos = 0

    def field() -> bytes:
        nonlocal pos
        n = struct.unpack(">H", body[pos:pos + 2])[0]
        value = body[pos + 2:pos + 2 + n]
        pos += 2 + n
        return value

    protocol = field()
    level, flags = body[pos], body[pos + 1]
    pos += 4  # level, flags, keepalive
    info = {"protocol": protocol, "level": level, "client_id": field().decode()}
    if flags & 0x04:
        info["will_topic"] = field().decode()
        info["will_payload"] = field()
        info["will_retain"] = bool(flags & 0x20)
    return info


class WebSocket:
    """Client side of RFC 6455: handshake, then read the server's text frames."""

    def __init__(self, port: int, path: str = "/ws"):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                           "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        reply = b""
        while not reply.endswith(b"\r\n\r\n"):
            reply += read_exact(self.sock, 1)
        assert reply.startswith(b"HTTP/1.1 101"), reply

    def text(self) -> str:
        while True:
            b0, b1 = read_exact(self.sock, 2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", read_exact(self.sock, 2))[0]
            elif n == 127:
                n = struct.unpack(">Q", read_exact(self.sock, 8))[0]
            mask = read_exact(self.sock, 4) if b1 & 0x80 else b""
            payload = read_exact(self.sock, n)
            if mask:
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            if b0 & 0x0F == 1:
                return payload.decode()
            assert b0 & 0x0F != 8, "server closed the WebSocket"

    def close(self):
        self.sock.close()


def wait_for(condition, timeout: float, what: str):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out after {timeout:.0f}s waiting for {what}")
