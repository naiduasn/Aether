import hashlib
import json
import time
import urllib.parse as u
import urllib.request as rq
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

manifest = json.loads(Path("samples.json").read_text())
url = "https://raw.githubusercontent.com/sgossner/VSCO-2-CE/" + manifest["revision"] + "/"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def fetch(e):
    f = Path("instruments") / Path(e["path"]).name
    if f.exists() and digest(f.read_bytes()) == e["sha256"]:
        return
    for n in range(4):
        try:
            b = rq.urlopen(url + u.quote(e["path"]), timeout=30).read()
            assert digest(b) == e["sha256"], "checksum mismatch"
            f.write_bytes(b)
            print(f, len(b), flush=True)
            return
        except Exception as ex:
            print(e["path"], ex, flush=True)
            time.sleep(n * 2 + 0.5)
    raise RuntimeError("Failed to fetch " + e["path"])


if __name__ == "__main__":
    Path("instruments").mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(fetch, manifest["files"]))
    print(len(manifest["files"]), "instruments verified", flush=True)
