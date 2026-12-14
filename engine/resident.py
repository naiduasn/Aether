"""Private volume transport. The caller owns cache lookup and publication."""

import socket
import struct
import subprocess
from time import monotonic

REPLY = struct.Struct("<QQdd4I")


class Renderer:
    def __init__(self, host, identity):
        self.command = [host, "--stream-volume"]
        self.identity = identity
        self.ticket = 0
        self.child = None

    def close(self):
        if self.child is not None:
            self.sock.close()
            try:
                self.child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
            self.child = None

    def render(self, request, timeout):
        start = monotonic()
        deadline = start + timeout

        def arm():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            self.sock.settimeout(remaining)

        def read(size):
            data = bytearray(size)
            view = memoryview(data)
            while view:
                arm()
                n = self.sock.recv_into(view)
                if not n:
                    raise ConnectionError("short Metal response")
                view = view[n:]
            return data

        try:
            if self.child is None:
                self.sock, peer = socket.socketpair()
                try:
                    with peer:
                        self.child = subprocess.Popen(self.command, stdin=peer, stdout=peer)
                except BaseException:
                    self.sock.close()
                    raise
                if read(len(self.identity)) != self.identity:
                    raise ValueError("renderer identity mismatch")
            self.ticket += 1
            arm()
            self.sock.sendall(struct.pack("<Q", self.ticket) + request)
            ticket, size, gpu, setup, compiled, uploaded, data, rgb = REPLY.unpack(
                read(REPLY.size)
            )
            w, h = struct.unpack_from("<II", request)
            if ticket != self.ticket or size != w * h * 12:
                raise ValueError("invalid Metal response")
            pixels = read(size)
            wall = monotonic() - start
            return pixels, dict(
                native_s=wall, gpu_s=gpu if 0 < gpu <= wall else None,
                setup_s=setup if 0 <= setup <= wall else None,
                compiled=compiled, uploaded=uploaded, new_data=data, new_rgb=rgb,
            )
        except BaseException as exc:
            if self.child is not None:
                self.child.kill()
            self.close()
            if isinstance(exc, TimeoutError):
                raise subprocess.TimeoutExpired(self.command, timeout) from exc
            if isinstance(exc, ConnectionError):
                raise subprocess.CalledProcessError(1, self.command) from exc
            raise
