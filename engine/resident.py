"""Private volume transport. The caller owns cache lookup and publication."""

import socket
import struct
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from time import monotonic

REPLY = struct.Struct("<QQdd4I")


def ordered(items, width, submit):
    """A lane stays reserved through consumption, even when a later lane wins."""
    if width not in (1, 2, 3):
        raise ValueError("expected one to three lanes")
    pending = deque()
    for index, item in enumerate(items):
        pending.append(submit(index % width, item))
        if len(pending) == width:
            yield pending.popleft()()
    while pending:
        yield pending.popleft()()


def arm(sock, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    sock.settimeout(remaining)


def read(sock, size, deadline):
    data = bytearray(size)
    view = memoryview(data)
    while view:
        arm(sock, deadline)
        n = sock.recv_into(view)
        if not n:
            raise ConnectionError("short Metal response")
        view = view[n:]
    return data


class Renderer:
    def __init__(self, host, identity, width=1):
        if width not in (1, 2, 3):
            raise ValueError("expected one to three lanes")
        self.command = [host, "--stream-volume"]
        self.identity = identity
        self.width = width
        self.ticket = 0
        self.child = None
        self.sockets = []

    def close(self):
        for sock in self.sockets:
            sock.close()
        self.sockets.clear()
        if self.child is not None:
            try:
                self.child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
            self.child = None

    def start(self, deadline):
        with ExitStack() as stack:
            peers = []
            for _ in range(self.width):
                sock, peer = socket.socketpair()
                self.sockets.append(sock)
                peers.append(stack.enter_context(peer))
            fds = [peer.fileno() for peer in peers[1:]]
            self.child = subprocess.Popen(
                [*self.command, *map(str, fds)],
                stdin=peers[0],
                stdout=peers[0],
                pass_fds=fds,
            )
        if read(self.sockets[0], len(self.identity), deadline) != self.identity:
            raise ValueError("renderer identity mismatch")

    def exchange(self, lane, ticket, request, start, timeout):
        sock = self.sockets[lane]
        deadline = start + timeout
        arm(sock, deadline)
        sock.sendall(struct.pack("<Q", ticket) + request)
        tag, size, gpu, setup, compiled, uploaded, data, rgb = REPLY.unpack(
            read(sock, REPLY.size, deadline)
        )
        w, h = struct.unpack_from("<II", request)
        if tag != ticket or size != w * h * 12:
            raise ValueError("invalid Metal response")
        pixels = read(sock, size, deadline)
        end = monotonic()
        wall = end - start
        return pixels, {
            "native_s": wall,
            "gpu_s": gpu if 0 < gpu <= wall else None,
            "setup_s": setup if 0 <= setup <= wall else None,
            "compiled": compiled,
            "uploaded": uploaded,
            "new_data": data,
            "new_rgb": rgb,
            "ticket": ticket,
            "lane": lane,
            "completed_s": end - self.origin,
        }

    def submit(self, pool, lane, request, timeout):
        # Called only from the scheduling thread. Workers own distinct sockets.
        start = monotonic()
        try:
            if self.child is None:
                self.origin = start
                self.start(start + timeout)
            self.ticket += 1
            future = pool.submit(
                self.exchange, lane, self.ticket, request, start, timeout
            )
        except (TimeoutError, ConnectionError) as exc:
            self.failed(exc, timeout)

        def result():
            try:
                return future.result()
            except (TimeoutError, ConnectionError) as exc:
                self.failed(exc, timeout)

        return result

    def failed(self, exc, timeout):
        if isinstance(exc, TimeoutError):
            raise subprocess.TimeoutExpired(self.command, timeout) from exc
        raise subprocess.CalledProcessError(
            self.child.poll() or 1, self.command
        ) from exc

    def schedule(self, items, submit):
        pool = ThreadPoolExecutor(max_workers=self.width)
        try:
            yield from ordered(items, self.width, lambda lane, x: submit(pool, lane, x))
        except BaseException:
            if self.child is not None:
                self.child.kill()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            self.close()

    def render(self, request, timeout):
        """Synchronous client for a succession of individual requests."""
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                return self.submit(pool, 0, request, timeout)()
        except BaseException:
            if self.child is not None:
                self.child.kill()
            self.close()
            raise
