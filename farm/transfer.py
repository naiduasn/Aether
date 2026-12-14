"""Bounded, whole-file HTTPS transfers shared by the editor and portable Mac worker."""

import hashlib
import http.client
import json
import shutil
import zipfile
from pathlib import PurePosixPath

LIMIT = 1024**3


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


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


def unpack(archive, folder, result=False):
    # Never call extractall. The destination is a fresh private staging directory.
    folder.mkdir()
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        check(
            len(entries) <= 4096 and sum(e.file_size for e in entries) <= LIMIT, "oversize bundle"
        )
        for entry in entries:
            path = relative(entry.filename)
            if result:
                check(
                    str(path)
                    in {
                        "movie.mp4",
                        "comparison.json",
                        "receipt.json",
                        "timing.json",
                        "frames.json",
                        "render.json",
                        "ready.jsonl",
                        "farm.json",
                    },
                    "unexpected result",
                )
            else:
                check(
                    str(path) == "job.json"
                    or (path.parts[0] == "project" and path.suffix == ".json")
                    or (path.parts[0] == "instruments" and path.suffix.lower() == ".wav"),
                    "unexpected input",
                )
            check(entry.compress_type == zipfile.ZIP_STORED, "expected an uncompressed bundle")
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as source, target.open("xb") as dest:
                shutil.copyfileobj(source, dest)


def request(
    config, context, token, method, endpoint, *, upload=None, download=None, data=None, headers=None
):
    client = http.client.HTTPSConnection(
        config["host"], config["port"], context=context, timeout=660
    )
    fields = {"Authorization": "Bearer " + token, **(headers or {})}
    try:
        if upload:
            fields["Content-Length"] = str(upload.stat().st_size)
            fields["X-SHA256"] = sha(upload)
            with upload.open("rb") as body:
                client.request(method, endpoint, body, fields)
        else:
            fields["Content-Type"] = "application/json"
            client.request(method, endpoint, json.dumps(data) if data is not None else None, fields)
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(
                f"{endpoint}: HTTP {response.status} {response.read(512).decode(errors='replace')}"
            )
        if download:
            size = int(response.getheader("Content-Length"))
            check(0 < size <= LIMIT, "invalid download size")
            with download.open("xb") as f:
                shutil.copyfileobj(response, f)
            check(
                download.stat().st_size == size and sha(download) == response.getheader("X-SHA256"),
                "download checksum mismatch",
            )
            return
        return json.load(response)
    finally:
        client.close()
