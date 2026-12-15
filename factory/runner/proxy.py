"""The agent's only way out: an HTTP proxy that tunnels to a short list of hosts.

It runs in its own container, on the agent's internal network and on the default one.
The agent's container has no route anywhere else, so what this file allows is all it can reach.
Only `CONNECT host:port` is understood (HTTPS). The tunnel carries encrypted bytes the
proxy never reads; it checks the name and the port, once, before it connects.
Anything else, plain HTTP included, gets 403. Standard library only.

    RUNNER_PROXY_ALLOW=host:port,host:port python3 proxy.py
"""

import os
import select
import socket
import socketserver
import threading

PORT = 3128
IDLE_SECONDS = 900  # a tunnel with no traffic for this long is closed
MAX_TUNNELS = 64  # connections served at once; the next gets 503
MAX_HEADER_LINES = 100
ALLOWED = {
    item.strip().lower()
    for item in os.environ.get("RUNNER_PROXY_ALLOW", "").split(",")
    if item.strip()
}


slots = threading.BoundedSemaphore(MAX_TUNNELS)


def tunnel(one: socket.socket, other: socket.socket) -> None:
    """Copy bytes both ways until either side closes or nothing moves for IDLE_SECONDS."""
    sockets = [one, other]
    while True:
        ready, _, _ = select.select(sockets, [], [], IDLE_SECONDS)
        if not ready:
            return
        for source in ready:
            data = source.recv(65536)
            if not data:
                return
            (other if source is one else one).sendall(data)


class Handler(socketserver.StreamRequestHandler):
    # Unbuffered: a buffered reader would swallow the bytes a client sends right after its
    # CONNECT (a TLS hello, say), and the tunnel would never carry them.
    rbufsize = 0

    def reply(self, status: str) -> None:
        self.wfile.write(f"HTTP/1.1 {status}\r\nConnection: close\r\n\r\n".encode())

    def handle(self) -> None:
        if not slots.acquire(blocking=False):
            return self.reply("503 Service Unavailable: too many tunnels")
        try:
            self.serve()
        finally:
            slots.release()

    def serve(self) -> None:
        self.request.settimeout(30)
        words = self.rfile.readline(2048).decode("latin-1").split()
        for _ in range(MAX_HEADER_LINES):  # the headers say nothing we need
            if self.rfile.readline(2048).strip() == b"":
                break
        if len(words) != 3 or words[0] != "CONNECT":
            return self.reply("403 Forbidden: only CONNECT to an allowed host")
        if words[1].lower() not in ALLOWED:
            return self.reply("403 Forbidden: this host and port are not allowed")
        host, _, port = words[1].rpartition(":")
        try:
            upstream = socket.create_connection((host, int(port)), timeout=10)
        except OSError:
            return self.reply("502 Bad Gateway")
        with upstream:
            # Connected: from here on a tunnel may be quiet for a long while (a model that thinks).
            upstream.settimeout(IDLE_SECONDS)
            self.request.settimeout(IDLE_SECONDS)
            self.reply("200 Connection established")
            tunnel(self.request, upstream)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with Server(("0.0.0.0", PORT), Handler) as server:
        server.serve_forever()
