"""Memory-limited, offline Unity texture decoder for administration previews."""

import ctypes
import io
import os
import sys


_MEMORY_LIMIT = 512 * 1024 * 1024
_MAX_IMAGE = 4096 * 4096
_MAX_PNG = 4 * 1024 * 1024
_MAX_INPUT = 16 * 1024 * 1024 + 29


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
    output = io.BytesIO()
    texture.image.save(output, format="PNG")
    result = output.getvalue()
    if len(result) > _MAX_PNG:
        raise ValueError("preview image is too large")
    return result


def main():
    try:
        job = _limit_resources()
    except (OSError, ValueError, ImportError, AttributeError):
        return 3
    try:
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
