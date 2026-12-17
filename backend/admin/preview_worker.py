"""Memory-limited, offline Unity texture decoder for administration previews."""

import ctypes
import io
import os
import struct
import sys
import zlib


_MEMORY_LIMIT = 512 * 1024 * 1024
_MAX_IMAGE = 4096 * 4096
_MAX_PNG = 4 * 1024 * 1024
_MAX_INPUT = 16 * 1024 * 1024 + 29
_MAX_FRAME = _MAX_INPUT + 6 * 1024 * 1024 + 4
_np = None


def _limit_resources():
    if sys.platform == "win32":
        from ctypes import wintypes

        class BasicLimit(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class ExtendedLimit(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimit),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = 0x100
        limits.ProcessMemoryLimit = _MEMORY_LIMIT
        if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())
        return job

    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    maximum = min(value for value in (soft, hard, _MEMORY_LIMIT) if value != resource.RLIM_INFINITY)
    resource.setrlimit(resource.RLIMIT_AS, (maximum, hard))
    return None


def _png_chunk(tag, data):
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return b"".join((struct.pack(">I", len(data)), tag, data, struct.pack(">I", crc)))


def _encode_png(image):
    width, height = image.size
    channels = {"L": (1, 0), "LA": (2, 4), "RGB": (3, 2), "RGBA": (4, 6)}.get(image.mode)
    if channels is not None:
        count, color_type = channels
        stride = width * count
        raw_size = height * (stride + 1)
        stored_size = raw_size + ((raw_size + 65534) // 65535) * 5 + 64
        if stored_size <= _MAX_PNG:
            raw = image.tobytes()
            if _np is not None:
                rows = _np.frombuffer(raw, dtype=_np.uint8).reshape(height, stride)
                scanlines = _np.empty((height, stride + 1), dtype=_np.uint8)
                scanlines[:, 0] = 0
                scanlines[:, 1:] = rows
                compressed = zlib.compress(scanlines, 0)
            else:
                scanlines = bytearray(raw_size)
                for row in range(height):
                    source = row * stride
                    target = row * (stride + 1) + 1
                    scanlines[target:target + stride] = raw[source:source + stride]
                compressed = zlib.compress(scanlines, 0)
            return (b"\x89PNG\r\n\x1a\n"
                    + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
                    + _png_chunk(b"IDAT", compressed)
                    + _png_chunk(b"IEND", b""))
    from PIL import Image
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _prewarm_fast_encoder():
    global _np
    try:
        import numpy
        _np = numpy
    except ImportError:
        _np = None
    zlib.compress(b"", 0)
    from PIL import Image
    output = io.BytesIO()
    Image.new("RGBA", (2, 2)).save(output, format="PNG")


def _prewarm():
    _prewarm_fast_encoder()
    import UnityPy  # noqa: F401
    from fsspec.implementations.memory import MemoryFileSystem  # noqa: F401
    from UnityPy.export import Texture2DConverter as converter
    from UnityPy.helpers import Tpk
    Tpk.get_common_strings()
    for block in ((4, 4), (5, 5), (6, 6), (8, 8), (10, 10), (12, 12)):
        try:
            converter.get_astc_context(block)
        except Exception:
            continue
    import importlib
    importlib.import_module("admin.bundle_editor")


def _decode(data, expected_name):
    import UnityPy
    from fsspec.implementations.memory import MemoryFileSystem

    environment = UnityPy.load(data, fs=MemoryFileSystem(), path="")
    matches = []
    for obj in environment.objects:
        if obj.type.name == "Texture2D":
            texture = obj.read()
            if texture.m_Name == expected_name:
                matches.append(texture)
    if len(matches) != 1:
        raise ValueError("preview texture is missing or ambiguous")
    texture = matches[0]
    if (not 0 < texture.m_Width <= 4096 or not 0 < texture.m_Height <= 4096
            or texture.m_Width * texture.m_Height > _MAX_IMAGE):
        raise ValueError("preview texture dimensions are unsupported")
    if texture.m_StreamData and (texture.m_StreamData.size or texture.m_StreamData.path):
        raise ValueError("streamed preview textures are unsupported")
    result = _encode_png(texture.image)
    if len(result) > _MAX_PNG:
        raise ValueError("preview image is too large")
    return result


def _read_exact(stream, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


def _write_frame(stream, status, payload):
    stream.write(struct.pack(">IB", len(payload) + 1, status))
    if payload:
        stream.write(payload)


def _resident_main():
    protocol_in = sys.stdin.buffer
    sys.stdout.flush()
    saved = os.dup(1)
    protocol_out = os.fdopen(saved, "wb", buffering=0)
    try:
        with open(os.devnull, "wb") as null:
            os.dup2(null.fileno(), 1)
            _prewarm()
            _write_frame(protocol_out, 0, b"")
            while True:
                header = _read_exact(protocol_in, 4)
                if header is None:
                    return 0
                length = int.from_bytes(header, "big")
                if not 3 <= length <= _MAX_FRAME:
                    return 2
                frame = _read_exact(protocol_in, length)
                if frame is None:
                    return 0
                opcode = frame[0]
                name_length = int.from_bytes(frame[1:3], "big")
                if 3 + name_length > len(frame):
                    return 2
                try:
                    if opcode == 0:
                        expected_name = frame[3:3 + name_length].decode("utf-8")
                        result = _decode(frame[3 + name_length:], expected_name)
                    elif opcode == 1:
                        if name_length:
                            return 2
                        from admin.bundle_api import process
                        result = process(frame[3:])
                    else:
                        return 2
                except (Exception, MemoryError):
                    _write_frame(protocol_out, 1, b"")
                    continue
                _write_frame(protocol_out, 0, result)
    finally:
        protocol_out.close()


def main():
    try:
        job = _limit_resources()
    except (OSError, ValueError, ImportError, AttributeError):
        return 3
    try:
        if sys.argv[1:] == ["--resident"]:
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
                os.environ[name] = "1"
            return _resident_main()
        editing = sys.argv[1:] == ["--bundle-editor"]
        limit = _MAX_INPUT + 6 * 1024 * 1024 + 4 if editing else _MAX_INPUT
        data = sys.stdin.buffer.read(limit + 1)
        if len(data) > limit or len(sys.argv) != 2:
            return 2
        for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ[name] = "1"
        sys.stdout.flush()
        saved = os.dup(1)
        try:
            with open(os.devnull, "wb") as null:
                os.dup2(null.fileno(), 1)
                if editing:
                    from pathlib import Path
                    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
                    from admin.bundle_api import process
                    result = process(data)
                else:
                    result = _decode(data, sys.argv[1])
        finally:
            sys.stdout.flush()
            os.dup2(saved, 1)
            os.close(saved)
        sys.stdout.buffer.write(result)
        return 0
    except (Exception, MemoryError):
        return 2
    finally:
        del job


if __name__ == "__main__":
    sys.exit(main())
