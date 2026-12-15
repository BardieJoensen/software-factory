"""Tier 2: the proxy, run in this process against small servers on loopback.

Every assertion has a message of its own: the gate self-test looks for it in the output.
"""

import socket
import socketserver
import threading
from collections.abc import Iterator

import pytest

from factory.runner import proxy


class Echo(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while data := self.request.recv(1024):
            self.request.sendall(data)


def serve(handler: type[socketserver.BaseRequestHandler]) -> socketserver.ThreadingTCPServer:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def servers(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    """An echo server and the proxy in front of it, which allows only the echo server."""
    echo, front = serve(Echo), serve(proxy.Handler)
    target = f"127.0.0.1:{echo.server_address[1]}"
    monkeypatch.setattr(proxy, "ALLOWED", {target})
    yield target, f"127.0.0.1:{front.server_address[1]}"
    for server in (echo, front):
        server.shutdown()
        server.server_close()


def connect(address: str) -> socket.socket:
    host, _, port = address.rpartition(":")
    sock = socket.socket()  # not create_connection: a test patches that for the proxy's sake
    sock.settimeout(5)
    sock.connect((host, int(port)))
    return sock


def read_head(sock: socket.socket) -> bytes:
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1)
    return head


def test_bytes_sent_right_after_the_connect_are_not_lost(servers: tuple[str, str]) -> None:
    target, address = servers
    with connect(address) as sock:
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\nEARLY-BYTES".encode())
        head = read_head(sock)
        assert head.startswith(b"HTTP/1.1 200"), f"the proxy refused an allowed host: {head!r}"
        echoed = sock.recv(1024)
    assert echoed == b"EARLY-BYTES", f"bytes sent with the CONNECT were lost: {echoed!r}"


def test_a_tunnel_waits_for_traffic_as_long_as_the_idle_limit_not_the_connect_limit(
    servers: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target, address = servers
    opened: list[socket.socket] = []
    real = socket.create_connection

    def recording(*args: object, **kwargs: object) -> socket.socket:
        opened.append(real(*args, **kwargs))  # type: ignore[arg-type]
        return opened[-1]

    monkeypatch.setattr(proxy.socket, "create_connection", recording)
    with connect(address) as sock:
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
        read_head(sock)
        sock.sendall(b"ping")
        assert sock.recv(1024) == b"ping", "the tunnel did not carry a byte"
        assert opened[0].gettimeout() == proxy.IDLE_SECONDS == 900, (
            f"the tunnel's own timeout is {opened[0].gettimeout()} s, not the idle limit of 900 s"
        )


def test_the_proxy_refuses_with_503_beyond_its_limit_of_tunnels(
    servers: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target, address = servers
    assert proxy.MAX_TUNNELS == 64, f"the proxy's limit is {proxy.MAX_TUNNELS}, not 64"
    monkeypatch.setattr(proxy, "slots", threading.BoundedSemaphore(2))
    held = []
    for _ in range(2):
        sock = connect(address)
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
        assert read_head(sock).startswith(b"HTTP/1.1 200"), "a tunnel within the limit was refused"
        held.append(sock)
    with connect(address) as sock:
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
        answer = sock.recv(1024)
    for sock in held:
        sock.close()
    assert answer.startswith(b"HTTP/1.1 503"), f"a tunnel beyond the limit got: {answer!r}"
