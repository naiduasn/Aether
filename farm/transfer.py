"""Resumable, content-addressed HTTPS transfers shared by the editor and portable Mac worker.

Every file travels as an immutable blob named by its SHA-256. Uploads append at an offset the
receiver confirms and downloads continue with an HTTP range. Both ends hash the complete bytes,
so an interrupted or corrupted transfer is either resumed or discarded, never published.
"""

import hashlib
import http.client
import json
import shutil
import time
from pathlib import PurePosixPath

LIMIT = 1024**3
TRIES = 60
PAUSE = 10


class Refused(RuntimeError):
    """The coordinator answered with an HTTP error. Retrying the same request cannot help."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest_name(value):
    check(
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value),
        "invalid SHA-256",
    )
    return value


def relative(name):
    path = PurePosixPath(name)
    check(
        bool(path.parts)
        and not path.is_absolute()
        and ".." not in path.parts
        and str(path) == name
        and "\\" not in name
        and "\0" not in name,
        "unsafe archive path",
    )
    return path


def request(
    config,
    context,
    token,
    method,
    endpoint,
    *,
    upload=None,
    offset=0,
    download=None,
    data=None,
    headers=None,
):
    """One HTTPS exchange. upload sends a file from offset; download appends to a .part file."""
    client = http.client.HTTPSConnection(
        config["host"], config["port"], context=context, timeout=660
    )
    fields = {"Authorization": "Bearer " + token, **(headers or {})}
    try:
        if upload:
            fields["Content-Length"] = str(upload.stat().st_size - offset)
            with upload.open("rb") as body:
                body.seek(offset)
                client.request(method, endpoint, body, fields)
        elif isinstance(data, bytes):
            fields["Content-Type"] = "application/octet-stream"
            client.request(method, endpoint, data, fields)
        else:
            fields["Content-Type"] = "application/json"
            client.request(method, endpoint, json.dumps(data) if data is not None else None, fields)
        response = client.getresponse()
        if download is not None and response.status in (200, 206):
            # A 200 answer restarts the file. Only 206 continues the bytes already held.
            with download.open("ab" if response.status == 206 else "wb") as f:
                shutil.copyfileobj(response, f, 1024 * 1024)
                if response.length:
                    raise http.client.IncompleteRead(b"", response.length)
            return response.status
        if response.status != 200:
            raise Refused(
                response.status,
                f"{endpoint}: HTTP {response.status} {response.read(512).decode(errors='replace')}",
            )
        return json.load(response)
    finally:
        client.close()


def patient(action, *args, **kwargs):
    """Repeat an idempotent transfer step while the network or coordinator is away."""
    for attempt in range(TRIES):
        try:
            return action(*args, **kwargs)
        except (OSError, http.client.HTTPException) as exc:
            if attempt == TRIES - 1:
                raise
            print(f"Transfer interrupted ({exc}). Resuming in {PAUSE} seconds.", flush=True)
            time.sleep(PAUSE)
        except Refused as exc:
            if exc.status < 500 or attempt == TRIES - 1:
                raise
            time.sleep(PAUSE)


def push(call, base, files):
    """Upload the missing blobs among files {sha256: path}. Returns bytes sent and blobs reused.

    call(method, endpoint, **kwargs) talks to one coordinator scope, e.g. /v1 or /v1/work/<id>.
    """
    sizes = {h: p.stat().st_size for h, p in files.items()}
    for h, size in sizes.items():
        digest_name(h)
        check(size <= LIMIT, f"{files[h]} exceeds 1 GiB")
    missing = patient(call, "POST", base + "/blobs", data=sizes)
    sent = discarded = 0
    held = sum(missing.values())
    for h, offset in missing.items():
        size = sizes[h]
        restarted = _push_file(call, base, digest_name(h), files[h], size, offset)
        discarded += int(restarted)
        sent += size - (0 if restarted else offset)
    return {
        "bytes": sent,
        "resumed_from": held,
        "discarded": discarded,
        "files": len(files),
        "reused": len(files) - len(missing),
    }


def _push_file(call, base, h, path, size, offset):
    restarted = False

    def send():
        nonlocal offset, restarted
        # A connection loss may follow a partial or even complete server write.
        # Reconcile before sending the body again, including after a broken pipe.
        if offset is None:
            remaining = call("POST", base + "/blobs", data={h: size})
            if h not in remaining:
                return
            offset = remaining[h]
        check(0 <= offset <= size, "invalid stored upload offset")
        cursor, offset = offset, None
        try:
            # A complete .part still needs a zero-byte PUT to promote it.
            reply = call(
                "PUT",
                f"{base}/blobs/{h}",
                upload=path,
                offset=cursor,
                headers={"Upload-Offset": str(cursor), "Upload-Length": str(size)},
            )
        except Refused as exc:
            if exc.status == 409:
                # Check the scope again. A withdrawn attempt also returns 409.
                remaining = call("POST", base + "/blobs", data={h: size})
                if h not in remaining:
                    return
                if remaining[h] == cursor:
                    raise
                offset = remaining[h]
                raise ConnectionError("upload offset changed") from exc
            if exc.status == 422 and not restarted:
                restarted = True
                offset = 0
                return False
            raise
        check(reply["offset"] == size, "incomplete upload acknowledgement")

    if patient(send) is False:
        patient(send)
    return restarted


def pull(call, endpoint, digest, target):
    """Download one blob to target, resuming a .part file. Returns the bytes transferred."""
    digest_name(digest)
    part = target.with_name(target.name + ".part")
    received = 0
    for _ in range(2):
        start = part.stat().st_size if part.exists() else 0
        if start > LIMIT:
            part.unlink()
            start = 0

        def download():
            # A previous request can leave more bytes even when it raises.
            cursor = part.stat().st_size if part.exists() else 0
            return call(
                "GET",
                endpoint,
                download=part,
                headers={"Range": f"bytes={cursor}-"} if cursor else None,
            )

        try:
            status = patient(download)
        except Refused as exc:
            if exc.status != 416:
                raise
            if part.is_file() and sha(part) == digest:
                part.replace(target)
                return received
            part.unlink(missing_ok=True)
            continue
        received += part.stat().st_size - (start if status == 206 else 0)
        if sha(part) == digest:
            part.replace(target)
            return received
        part.unlink()
    raise ValueError(f"download checksum mismatch for {target.name}")
