"""Worker wire format and coordinator-side resource policy."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

GIB = 1024**3
HEARTBEAT = 10
STALE = 3 * HEARTBEAT
Profile = Literal["preview", "production", "blender"]
Text = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f]+$")]
TOOLS = {
    "preview": ("clang++", "metal", "ffmpeg", "ffprobe", "libx264", "aac", "resonance"),
    "production": ("clang++", "make", "ffmpeg", "ffprobe", "libx264", "libx265", "alac", "linear"),
    # Advertised only by a worker started with --allow-blender.
    "blender": ("blender",),
}


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1, 2]
    arch: Text
    os_build: Text | None
    gpu: Text | None
    metal_error: Text | None
    memory: int = Field(ge=0)
    free: int = Field(ge=0)
    power: Literal["ac", "battery", "unknown"]
    ac_only: bool
    tools: dict[Text, Text] = Field(max_length=32)


def blockers(report: Report, profile: Profile, disk_bytes: int, memory_bytes: int) -> list[str]:
    reasons = []
    if report.version < 2:
        reasons.append("install the W0.4 worker update to receive jobs")
    if report.arch != "arm64" or not report.os_build:
        reasons.append("use native arm64 macOS with a readable OS build")
    if not report.gpu or report.metal_error:
        reasons.append(report.metal_error or "run the Metal compute probe")
    if report.ac_only and report.power != "ac":
        reasons.append(f"connect AC power (power is {report.power})")
    if report.free < disk_bytes:
        reasons.append(f"free disk: need {disk_bytes} bytes, have {report.free}")
    if report.memory < memory_bytes:
        reasons.append(f"physical memory: need {memory_bytes} bytes, have {report.memory}")
    hints = {
        "resonance": "pass --preview-python with the Resonance environment",
        "linear": "pass --production-python with NumPy, OpenEXR and Pillow",
        "metal": "install the Xcode Metal toolchain",
        "blender": "install Blender and start the worker with --allow-blender",
    }
    for tool in TOOLS[profile]:
        if tool not in report.tools:
            reasons.append(hints.get(tool, f"install or repair {tool}"))
    return reasons
