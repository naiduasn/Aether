"""Select a trusted cartoon picture backend. Only installed adapters on this fixed allowlist can run.

Every backend module exposes identity() -> 64 hex characters, binding its runtime, build, adapter and
output-affecting settings, and the CLI `python -B -m MODULE render PICTURE.json WIDTH HEIGHT FIRST END`.
It writes tightly packed opaque sRGB RGBA8 frames for the absolute, end-exclusive range to stdout.
A backend that cannot report its identity is unavailable. There is no fallback to another backend.

    python -m director.cartoon_backend identity NAME   print one backend's identity or fail
    python -m director.cartoon_backend available       JSON {name: identity} of the usable backends
"""

import importlib
import json
import re
import sys

# ponytail: a fixed table, not a plugin registry. A new renderer is a reviewed code change.
MODULES = {"synthetic": "director.cartoon", "godot": "director.cartoon_godot", "thorvg": "director.cartoon_thorvg"}
DEFAULT = "synthetic"


def module(backend):
    if backend not in MODULES:
        raise ValueError(f"unknown cartoon backend {backend!r}; expected one of {sorted(MODULES)}")
    return MODULES[backend]


def identity(backend=DEFAULT):
    """The backend's verified identity. Raises ValueError when it is unknown, missing or broken."""
    name = module(backend)
    try:
        value = importlib.import_module(name).identity()
    except ValueError:
        raise
    except Exception as exc:  # an adapter that is absent or cannot pin its runtime fails closed
        raise ValueError(f"cartoon backend {backend} is unavailable: {type(exc).__name__}: {exc}") from None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"cartoon backend {backend} returned an invalid identity")
    return value


def command(backend, picture, width, height, first, end):
    """The fixed renderer argv. Only allowlisted modules, never a path from a project or job."""
    return [sys.executable, "-B", "-m", module(backend), "render", str(picture),
            *(str(int(n)) for n in (width, height, first, end))]


def available():
    found = {}
    for backend in MODULES:
        try:
            found[backend] = identity(backend)
        except ValueError:
            pass
    return found


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv[:1] == ["identity"] and len(argv) == 2:
            print(identity(argv[1]))
        elif argv == ["available"]:
            print(json.dumps(available(), sort_keys=True))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except ValueError as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
