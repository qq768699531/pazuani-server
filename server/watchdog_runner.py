"""统一服务看门狗；业务代码由 server/main.py 组合启动。"""

import ctypes
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from ctypes import wintypes

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from server_address import SERVER_HOST, SERVER_PORT, SERVER_URL

if os.name == "nt":
    import msvcrt


POLL_SECONDS = 0.5
STABLE_SECONDS = 2.0
SERVER_DIR = Path(__file__).resolve().parent
PORT = SERVER_PORT
WATCH_DIRS = (SERVER_DIR / "account_service", SERVER_DIR / "news")
WATCH_FILES = (SERVER_DIR / "main.py", SERVER_DIR / "account_service" / "statements.sql")


def source_snapshot():
    files = {}
    for path in WATCH_FILES:
        files[path] = path.read_bytes()
    for directory in WATCH_DIRS:
        for path in directory.rglob("*.py"):
            if path.name.startswith("test_") or path.name == Path(__file__).name:
                continue
            files[path] = path.read_bytes()
        if directory.name == "news":
            page = directory / "index.html"
            files[page] = page.read_bytes()
    if not files:
        raise RuntimeError("未找到服务代码")
    return files


def validate_sources(files):
    for path, content in files.items():
        if path.suffix == ".py":
            compile(content, str(path), "exec", dont_inherit=True)


def acquire_singleton():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    ctypes.set_last_error(0)
    mutex = kernel.CreateMutexW(None, False, r"Local\PazuaniServiceWatcher")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        raise RuntimeError("自动监听器已运行")
    return mutex


def keep_children_in_job():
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
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimit()
    limits.BasicLimitInformation.LimitFlags = 0x2000
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    return job


def port_is_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        result = connection.connect_ex((SERVER_HOST, port))
        if result == 0:
            return False
        if result == 10061:
            return True
        raise OSError(result, "无法检查服务端口")


def start_service(launcher, port, log_stream):
    if not port_is_free(port):
        raise RuntimeError(f"端口 {port} 已被占用，未启动服务")
    process = subprocess.Popen(
        [sys.executable, "-u", str(launcher)], cwd=SERVER_DIR,
        stdin=subprocess.DEVNULL, stdout=log_stream, stderr=subprocess.STDOUT,
        close_fds=True, env={**os.environ, "PAZUANI_SERVER_PORT": str(port),
                             "PAZUANI_SERVER_ROOT_URL": SERVER_URL.geturl()},
    )
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError(f"服务启动失败，退出码 {process.returncode}")
    logging.info("自动监听：服务已启动 pid=%d", process.pid)
    return process


def stop_service(process):
    if process.poll() is not None:
        raise RuntimeError(f"服务已意外退出，退出码 {process.returncode}")
    process.terminate()
    process.wait(timeout=10)
    logging.info("自动监听：服务已停止 pid=%d", process.pid)


class ServiceReloader(FileSystemEventHandler):
    def __init__(self, launcher, port, log_stream):
        super().__init__()
        self.launcher = launcher
        self.port = port
        self.log_stream = log_stream
        self.process = None
        self.changed_at = None
        self.lock = threading.Lock()

    def reload_if_due(self):
        with self.lock:
            if self.changed_at is None or time.monotonic() - self.changed_at < STABLE_SECONDS:
                return
            self.changed_at = None
        validate_sources(source_snapshot())
        logging.info("自动监听：代码已稳定，准备重载")
        self.stop()
        self.process = start_service(self.launcher, self.port, self.log_stream)

    def stop(self):
        if self.process is not None:
            process = self.process
            self.process = None
            stop_service(process)

    def on_any_event(self, event):
        if event.is_directory or event.event_type not in ("created", "modified", "deleted", "moved"):
            return
        for name in (event.src_path, getattr(event, "dest_path", "")):
            path = Path(name)
            if path in WATCH_FILES:
                with self.lock:
                    self.changed_at = time.monotonic()
                return
            in_account_service = path.is_relative_to(WATCH_DIRS[0])
            in_news = path.is_relative_to(WATCH_DIRS[1])
            if ((in_account_service and path.suffix == ".py" and
                 not path.name.startswith("test_") and path.name != Path(__file__).name)
                    or (in_news and path == WATCH_DIRS[1] / "index.html")):
                with self.lock:
                    self.changed_at = time.monotonic()
                return


def watch(launcher, port, stop_path, log_stream):
    validate_sources(source_snapshot())
    reloader = ServiceReloader(launcher, port, log_stream)
    observer = Observer()
    for directory in {path.parent for path in WATCH_FILES}:
        observer.schedule(reloader, str(directory), recursive=False)
    for directory in WATCH_DIRS:
        observer.schedule(reloader, str(directory), recursive=True)
    observer.start()
    try:
        reloader.process = start_service(launcher, port, log_stream)
        while True:
            if reloader.process.poll() is not None:
                code = reloader.process.returncode
                reloader.process = None
                raise RuntimeError(f"服务意外退出，退出码 {code}；不自动重试")
            if stop_path.exists():
                reloader.stop()
                stop_path.unlink()
                logging.info("自动监听：按请求停止")
                return
            reloader.reload_if_due()
            time.sleep(POLL_SECONDS)
    finally:
        observer.stop()
        observer.join()
        reloader.stop()


def main():
    if len(sys.argv) != 1:
        raise SystemExit("watchdog_runner.py accepts no command-line arguments")
    if os.name != "nt":
        raise RuntimeError("自动监听器仅支持 Windows")
    root = SERVER_DIR.parent
    launcher = SERVER_DIR / "main.py"
    runtime = root / "runtime"
    control_dir = runtime / "private"
    log_path = runtime / f"resource-candidate-{PORT}.log"
    if not launcher.is_file():
        raise FileNotFoundError("服务入口不存在")
    control_dir.mkdir(parents=True, exist_ok=True)
    diagnostic_override = os.environ.get("PAZUANI_LOCAL_DIAGNOSTIC_LOG")
    for name in tuple(os.environ):
        if name.startswith("PAZUANI_"):
            del os.environ[name]
    os.environ.pop("PYTHONPATH", None)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["PAZUANI_SERVER_RUNTIME"] = str(runtime)
    diagnostic_marker = control_dir / "enable-diagnostics"
    if diagnostic_marker.is_file() or diagnostic_override:
        diagnostic_log = control_dir / "requests.jsonl"
        if not diagnostic_log.is_file():
            raise FileNotFoundError("诊断日志文件不存在，未启动服务。")
        if (diagnostic_override and
                Path(diagnostic_override).resolve() != diagnostic_log.resolve()):
            raise ValueError("诊断日志必须位于私有运行目录")
        os.environ["PAZUANI_LOCAL_DIAGNOSTIC_LOG"] = str(diagnostic_log)
    full_user = control_dir / "collection-test-user.txt"
    if full_user.is_file():
        os.environ["PAZUANI_COLLECTION_FULL_TEST_USER_FILE"] = str(full_user)
    lock_path = control_dir / "service-watcher.lock"
    stop_path = control_dir / "service-watcher.stop"
    with lock_path.open("a+b") as lock, log_path.open("a", encoding="utf-8", buffering=1) as log_stream:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        logging.basicConfig(stream=log_stream, level=logging.INFO,
                            format="%(asctime)s %(levelname)s: %(message)s")
        logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
        try:
            mutex = acquire_singleton()
            job = keep_children_in_job()
            if stop_path.exists():
                raise RuntimeError("停止标记仍存在，请核对后手动移除")
            logging.info("自动监听：已启动 pid=%d", os.getpid())
            logging.info("先启动模拟器并确认 adb devices 中设备状态为 device，再执行：adb -s <设备序列号> reverse tcp:53164 tcp:%d", PORT)
            logging.info("将 <设备序列号> 连同尖括号替换为 adb devices 显示的序列号。")
            logging.info("使用 adb -s <设备序列号> reverse --list 检查转发；设备重连后请重新检查。")
            logging.info("设备连接和转发不会产生服务日志；打开游戏发送请求后才会显示 HTTP 日志。")
            watch(launcher.resolve(), PORT, stop_path, sys.stdout)
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    main()
