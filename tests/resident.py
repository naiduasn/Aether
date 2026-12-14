"""Run with make build/core on a Metal Mac."""

import signal
import struct
import subprocess
import unittest

from engine import core, resident


def request(gain=1, value=1, texel=1, width=1, floats=4):
    shader = f"""
#include <metal_stdlib>
using namespace metal;
kernel void render(device float *out [[buffer(0)]],
                   device float *params [[buffer(2)]],
                   texture3d<float, access::read> tex [[texture(0)]],
                   uint2 pos [[thread_position_in_grid]]) {{
    for (int i = 0; i < 3; ++i)
        out[3 * pos.x + i] = {gain}.0f * params[0] + tex.read(uint3(0)).r;
}}
""".encode()
    return (
        struct.pack(
            "<12I4d2I",
            width,
            1,
            432,
            15,
            1,
            1,
            24,
            1,
            2,
            2,
            floats,
            len(shader),
            0,
            0,
            0,
            1,
            3,
            0,
        )
        + shader
        + bytes([texel]) * 8
        + struct.pack("<f", value)
        + bytes(4 * (floats - 1))
    )


@unittest.skipUnless(core.HOST.exists(), "make build/core first")
class Transport(unittest.TestCase):
    def setUp(self):
        self.identity = subprocess.check_output([core.HOST, "--identity"])
        self.renderer = resident.Renderer(core.HOST, self.identity)
        self.addCleanup(self.renderer.close)

    def test_invalidation(self):
        for payload, expected in [
            (request(), (1, 1, 1, 1)),
            (request(value=2), (0, 0, 0, 0)),
            (request(gain=2), (1, 0, 0, 0)),
            (request(texel=255), (0, 1, 0, 0)),
            (request(width=2, floats=8), (0, 1, 1, 1)),
        ]:
            pixels, costs = self.renderer.render(payload, 10)
            control = subprocess.check_output([core.HOST, "--volume"], input=payload)
            self.assertEqual(control, self.identity + pixels)
            self.assertEqual(
                tuple(
                    costs[k] for k in ("compiled", "uploaded", "new_data", "new_rgb")
                ),
                expected,
            )

    def test_crash_and_timeout(self):
        payload = request()
        pixels, _ = self.renderer.render(payload, 10)
        self.renderer.child.kill()
        self.renderer.child.wait()
        with self.assertRaises(subprocess.CalledProcessError):
            self.renderer.render(payload, 10)
        self.assertEqual(self.renderer.render(payload, 10)[0], pixels)
        self.renderer.child.send_signal(signal.SIGSTOP)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.renderer.render(payload, 0.1)
        self.assertEqual(self.renderer.render(payload, 10)[0], pixels)


class Ordering(unittest.TestCase):
    def test_bounded_reverse_completion(self):
        for width in (1, 2, 3):
            active = {}
            completed = []

            def submit(lane, item, active=active, width=width, completed=completed):
                self.assertNotIn(lane, active)
                active[lane] = item
                self.assertLessEqual(len(active), width)

                def consume():
                    for ticket in reversed(active.values()):
                        if ticket not in completed:
                            completed.append(ticket)
                    return active.pop(lane)

                return consume

            published = list(resident.ordered(range(8), width, submit))
            self.assertEqual(completed[:width], list(reversed(range(width))))
            self.assertEqual(published, list(range(8)))
            self.assertFalse(active)
        for n in (0, 4):
            with self.assertRaises(ValueError):
                list(resident.ordered([], n, None))

    def test_failure_stops_publication(self):
        published = []

        def submit(lane, item):
            def consume():
                if item == 1:
                    raise RuntimeError("failed request")
                published.append(item)

            return consume

        with self.assertRaisesRegex(RuntimeError, "failed request"):
            list(resident.ordered(range(8), 3, submit))
        self.assertEqual(published, [0])

    def test_malformed_reply(self):
        import socket
        from time import monotonic

        for ticket, size in ((2, 12), (1, 24)):
            renderer = resident.Renderer(core.HOST, b"")
            client, peer = socket.socketpair()
            with client, peer:
                renderer.sockets.append(client)
                peer.sendall(resident.REPLY.pack(ticket, size, 0, 0, 0, 0, 0, 0))
                with self.assertRaisesRegex(ValueError, "invalid Metal response"):
                    renderer.exchange(0, 1, request(), monotonic(), 1)
