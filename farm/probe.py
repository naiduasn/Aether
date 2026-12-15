"""Read the chosen scratch volume and exercise the actual Metal device."""

import platform
import shutil
import subprocess
import tempfile
from pathlib import Path


def output(*args):
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=30, check=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def metal():
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder) / "probe"
        try:
            subprocess.run(
                [
                    "clang++",
                    "-std=c++17",
                    "-fobjc-arc",
                    Path(__file__).with_suffix(".mm"),
                    "-framework",
                    "Foundation",
                    "-framework",
                    "Metal",
                    "-o",
                    binary,
                ],
                capture_output=True,
                timeout=60,
                check=True,
            )
            name = subprocess.run(
                [binary], capture_output=True, timeout=30, check=True, text=True
            ).stdout.strip()
            if name:
                return name, None
        except (OSError, subprocess.SubprocessError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            if isinstance(detail, bytes):
                detail = detail.decode(errors="replace")
            return None, "Metal probe failed: " + " ".join(detail.split())[:220]
        return None, "Metal probe returned no device name"


def capabilities(preview_python, production_python):
    tools = {}
    for name, args in {
        "clang++": ("clang++", "--version"),
        "make": ("make", "--version"),
        "metal": ("xcrun", "-sdk", "macosx", "metal", "--version"),
        "ffmpeg": ("ffmpeg", "-version"),
        "ffprobe": ("ffprobe", "-version"),
        "uv": ("uv", "--version"),
        "resonance": (
            preview_python,
            "-I",
            "-c",
            "import platform,resonance,numpy,scipy,soundfile; print(platform.python_version(),numpy.__version__,scipy.__version__,soundfile.__version__)",
        ),
        "linear": (
            production_python,
            "-I",
            "-c",
            "import platform,numpy,OpenEXR,PIL; print(platform.python_version(),numpy.__version__,OpenEXR.__version__,PIL.__version__)",
        ),
    }.items():
        version = output(*args)
        if version:
            tools[name] = version.splitlines()[0][:256]
    for line in output("ffmpeg", "-hide_banner", "-encoders").splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[1] in {"libx264", "aac", "libx265", "alac"}:
            tools[fields[1]] = "present"
    gpu, error = metal()
    return {
        "arch": platform.machine(),
        "os_build": output("sw_vers", "-buildVersion") or None,
        "gpu": gpu,
        "metal_error": error,
        "memory": int(output("sysctl", "-n", "hw.memsize") or 0),
        "tools": tools,
    }


def report(static, scratch, ac_only):
    power = output("pmset", "-g", "batt")
    source = (
        "ac" if "'AC Power'" in power else "battery" if "'Battery Power'" in power else "unknown"
    )
    return dict(
        version=2, **static, free=shutil.disk_usage(scratch).free, power=source, ac_only=ac_only
    )
