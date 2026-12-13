import urllib.parse as u
import urllib.request as rq
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

url = "https://raw.githubusercontent.com/sgossner/VSCO-2-CE/440300901dfe9275fd84e0b7763af1f8443ae62e/"


def fetch(p):
    f = Path("instruments") / Path(p).name
    if f.exists() and f.stat().st_size > 10000:
        return
    for n in range(4):
        try:
            b = rq.urlopen(url + u.quote(p), timeout=30).read()
            assert b[:4] in [b"RIFF", b"RF64"]
            f.write_bytes(b)
            print(f, len(b), flush=True)
            return
        except Exception as e:
            print(e, flush=True)
            time.sleep(n * 2 + 0.5)
    raise RuntimeError("Failed to fetch " + p)


if __name__ == "__main__":
    Path("instruments").mkdir(exist_ok=True)
    paths = Path("sources.txt").read_text().splitlines()
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(fetch, paths))
