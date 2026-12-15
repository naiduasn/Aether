"""Checked full scores shared across placements. Each output owns its WAVs and mix."""

from contextlib import contextmanager
import fcntl
import json
import os
import platform
from pathlib import Path
import shutil
import sys
import tempfile
import weakref

from . import preview
from .revision import canonical, digest

FORMAT = 1


def _tree(folder):
    return {str(p.relative_to(folder)): preview.sha(p) for p in sorted(Path(folder).rglob("*.py"))}


def _copy(src, dst):
    # APFS copy-on-write keeps large buses independent without duplicating their blocks.
    if sys.platform == "darwin":
        import ctypes
        clone = getattr(ctypes.CDLL(None), "clonefile", None)
        if clone is not None and clone(os.fsencode(src), os.fsencode(dst), 0) == 0:
            return
    shutil.copyfile(src, dst)
    if preview.sha(src) != preview.sha(dst):
        raise OSError("score copy differs from its source")


@contextmanager
def _lock(root, mode):
    # Lock the stable store directory, never an entry that repair can rename.
    # A missing or un-lockable cache is optional. Output errors still propagate.
    fd = None
    try:
        try:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(fd, mode)
        except OSError:
            yield False
        else:
            yield True
    finally:
        if fd is not None:
            os.close(fd)


class ScoreCache:
    def __init__(self, cache=None, *, scratch=None):
        if cache is None:
            cache = tempfile.mkdtemp(prefix="score-cache-", dir=scratch)
            weakref.finalize(self, shutil.rmtree, cache, True)
        self.root = Path(cache) / f"score-v{FORMAT}"  # its own namespace in a cache shared with frames
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass  # Publication can fail on a read-only volume.
        self._made = set()
        self._code = None

    def code(self):
        if self._code is None:
            import numpy
            import resonance
            import scipy
            import soundfile
            self._code = dict(format=FORMAT, preview=preview.sha(preview.__file__),
                              cache=preview.sha(__file__), python=sys.version, host=platform.uname(),
                              soundfile=soundfile.__version__, resonance=_tree(Path(resonance.__file__).parent),
                              numpy=numpy.__version__, scipy=scipy.__version__, libsndfile=soundfile.__libsndfile_version__)
        return self._code

    def key(self, plan, seconds, rate, instruments):
        # Each sampled event pins the manifest in the plan. Recheck the actual selected WAVs.
        preview.verified_bank(plan, instruments)
        preview.verified_clips(plan, rate)  # dialogue: the exact verified bytes the plan's sha256 and timing name
        return digest(dict(code=self.code(), plan=plan, seconds=seconds, rate=rate))

    def materialize(self, plan, seconds, rate, instruments, folder):
        folder = Path(folder)
        key = self.key(plan, seconds, rate, instruments)
        entry = self.root / key
        with _lock(self.root, fcntl.LOCK_SH) as locked:
            meta = self._load(entry) if locked else None
            if meta is not None:
                status = "shared" if key in self._made else "cached"
                return self._copy_out(entry, meta, folder), meta["report"], status
        from resonance import pcm_sha256, write
        mix, report = preview.score(plan, seconds, rate, instruments, folder / "stems")
        write(folder / "score.wav", mix, rate)
        # Bind decoded PCM evidence to the exact WAV bytes verified on every reuse.
        report["pcm"] = dict(score_pcm_sha256=pcm_sha256(folder / "score.wav")[0],
                             stems={k: preview.pcm_sha(v) for k, v in report["files"].items()})
        try:
            self._store(entry, mix, report, folder)
            self._made.add(key)
        except OSError:
            pass  # A full or read-only cache only costs reuse.
        return mix, report, "computed"  # the caller owns it; the store holds its own copy

    def _store(self, entry, mix, report, folder):
        import numpy as np
        stage = Path(tempfile.mkdtemp(prefix=".tmp-", dir=self.root))
        try:
            (stage / "stems").mkdir()
            files = {"score.wav": folder / "score.wav"}
            for path in report["files"].values():
                files[f"stems/{Path(path).name}"] = Path(path)
            bus = folder / "stems/stem-bus-float64.wav"
            if bus.is_file():
                files[f"stems/{bus.name}"] = bus
            for rel, src in files.items():
                _copy(src, stage / rel)
            np.save(stage / "mix.npy", np.ascontiguousarray(mix), allow_pickle=False)
            files["mix.npy"] = None
            stems = {name: Path(path).name for name, path in report["files"].items()}
            meta = dict(format=FORMAT, report=dict(report, files=stems),
                        sha256={rel: preview.sha(stage / rel) for rel in files})
            (stage / "meta.json").write_bytes(canonical(dict(meta=meta, checksum=digest([entry.name, meta]))))
            # Scoring and staging run unlocked. A concurrent writer may have repaired
            # this key since the miss. Never remove an entry based on that stale read.
            with _lock(self.root, fcntl.LOCK_EX) as locked:
                if not locked:
                    raise OSError("score store lock unavailable")
                if entry.is_symlink() or (entry.exists() and not entry.is_dir()):
                    entry.unlink()
                elif entry.is_dir():
                    if self._load(entry) is not None:
                        return
                    shutil.rmtree(entry)
                os.rename(stage, entry)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def _load(self, entry):
        if entry.is_symlink() or not entry.is_dir():
            return None
        try:
            data = json.loads((entry / "meta.json").read_bytes())
            meta = data["meta"]
            if data["checksum"] != digest([entry.name, meta]):
                raise ValueError("wrong score or damaged metadata")
            if meta.get("format") != FORMAT or "mix.npy" not in meta["sha256"]:
                raise ValueError("unknown entry format")
            for rel, expected in meta["sha256"].items():
                path = Path(rel)
                if (rel not in ("score.wav", "mix.npy") and
                        (path.parent != Path("stems") or path.suffix != ".wav")):
                    raise ValueError("invalid score file")
                if preview.sha(entry / rel) != expected:
                    raise ValueError(f"{rel} does not match its digest")
            for name in meta["report"]["files"].values():
                if Path(name).name != name or f"stems/{name}" not in meta["sha256"]:
                    raise ValueError("invalid stem")
            return meta
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def _copy_out(self, entry, meta, folder):
        import numpy as np
        stems = folder / "stems"
        stems.mkdir(parents=True, exist_ok=True)
        for rel in meta["sha256"]:
            if rel != "mix.npy":
                _copy(entry / rel, folder / rel)
        meta["report"]["files"] = {name: str(stems / base) for name, base in meta["report"]["files"].items()}
        return np.load(entry / "mix.npy", allow_pickle=False)
