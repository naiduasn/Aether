"""Run OIDN 2 in a separate process on packed linear RGB float32 files."""
import ctypes as c
import os
import sys
import time
from pathlib import Path

lib = c.CDLL(os.environ["OIDN_LIBRARY"])
ptr, string, size = c.c_void_p, c.c_char_p, c.c_size_t


def bind(name, result, *args):
    fn = getattr(lib, "oidn" + name)
    fn.argtypes, fn.restype = args, result
    return fn


def check(device):
    msg = string()
    if bind("GetDeviceError", c.c_int, ptr, c.POINTER(string))(device, c.byref(msg)):
        raise RuntimeError(msg.value)


def device_for(backend):
    for i in range(bind("GetNumPhysicalDevices", c.c_int)()):
        kind = bind("GetPhysicalDeviceInt", c.c_int, c.c_int, string)(i, b"type")
        if kind == {"cpu": 1, "metal": 5}[backend]:
            device = bind("NewDeviceByID", ptr, c.c_int)(i)
            check(None)
            bind("CommitDevice", None, ptr)(device)
            check(device)
            return device
    raise RuntimeError(f"{backend} unavailable")


def run(backend, source, target, guides):
    start = time.perf_counter()
    width, height = 1920, 804
    length = width * height * 12
    data = bytearray(length * (3 if guides else 1))
    with open(source, "rb") as file:
        if file.readinto(data) != len(data):
            raise ValueError("Incomplete input")
    pixels = c.addressof(c.c_char.from_buffer(data))
    out = c.create_string_buffer(length)
    loaded = time.perf_counter()
    device = device_for(backend)
    rt = bind("NewFilter", ptr, ptr, string)(device, b"RT")
    check(device)
    inputs = bind("NewBuffer", ptr, ptr, size)(device, len(data))
    output = bind("NewBuffer", ptr, ptr, size)(device, length)
    check(device)
    bind("WriteBuffer", None, ptr, size, size, ptr)(inputs, 0, len(data), pixels)
    check(device)
    uploaded = time.perf_counter()
    image = bind("SetFilterImage", None, ptr, string, ptr, c.c_int,
                 size, size, size, size, size)
    for j, name in enumerate([b"color", b"albedo", b"normal"] if guides else [b"color"]):
        image(rt, name, inputs, 3, width, height, j*length, 0, 0)
    image(rt, b"output", output, 3, width, height, 0, 0, 0)
    bind("SetFilterBool", None, ptr, string, c.c_bool)(rt, b"hdr", True)
    bind("CommitFilter", None, ptr)(rt)
    check(device)
    ready = time.perf_counter()
    bind("ExecuteFilter", None, ptr)(rt)
    check(device)
    done = time.perf_counter()
    bind("ReadBuffer", None, ptr, size, size, ptr)(output, 0, length, out)
    check(device)
    downloaded = time.perf_counter()
    Path(target).write_bytes(out)
    written = time.perf_counter()
    bind("ReleaseFilter", None, ptr)(rt)
    for buffer in [inputs, output]:
        bind("ReleaseBuffer", None, ptr)(buffer)
    bind("ReleaseDevice", None, ptr)(device)
    print(loaded-start, uploaded-loaded, ready-uploaded, done-ready, downloaded-done, written-downloaded)


if __name__ == "__main__":
    run(*sys.argv[1:4], bool(int(sys.argv[4])))
