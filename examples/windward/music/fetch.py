import hashlib
import json
import time
import urllib.parse as u
import urllib.request as rq
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

manifest = json.loads((Path(__file__).resolve().parent / "samples.json").read_text())
url = "https://raw.githubusercontent.com/sgossner/VSCO-2-CE/" + manifest["revision"] + "/"
folder = Path("instruments")


def matches(b, e):
    return len(b) == e["bytes"] and hashlib.sha256(b).hexdigest() == e["sha256"]


def fetch(e):
    f = folder / Path(e["path"]).name
    if f.exists() and f.stat().st_size == e["bytes"] and matches(f.read_bytes(), e):
        return
    for n in range(4):
        try:
            b = rq.urlopen(url + u.quote(e["path"]), timeout=30).read()
            if not matches(b, e):
                raise ValueError(f"size or SHA-256 mismatch ({len(b)} bytes)")
            f.write_bytes(b)
            print(f, len(b), flush=True)
            return
        except Exception as ex:
            print(e["path"], ex, flush=True)
            time.sleep(n * 2 + 0.5)
    raise RuntimeError("Failed to fetch " + e["path"])


if __name__ == "__main__":
    folder.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(fetch, manifest["files"]))
    print(len(manifest["files"]), "instruments verified", flush=True)
