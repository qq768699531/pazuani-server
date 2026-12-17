"""统一服务看门狗；业务代码由 backend/main.py 组合启动。"""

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

from backend.server_address import SERVER_HOST, SERVER_PORT, admin_urls

if os.name == "nt":
    import msvcrt


POLL_SECONDS = 0.5
STABLE_SECONDS = 2.0
ROOT_DIR = Path(__file__).resolve().parent
WATCHDOG_PATH = Path(__file__).resolve()
SERVER_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"
PORT = SERVER_PORT
WATCH_DIRS = (SERVER_DIR / "account", SERVER_DIR / "database", SERVER_DIR / "news")
ADMIN_DIR = SERVER_DIR / "admin"
WATCH_FILES = (SERVER_DIR / "main.py", SERVER_DIR / "database" / "statements.sql",
               SERVER_DIR / "database" / "definition_statements.sql", SERVER_DIR / "database" / "admin_statements.sql")
FRONTEND_BUILD_COMMAND = ("npm", "run", "build")

IGNORED_DIRECTORY_NAMES = frozenset({
    "node_modules", "dist", "__pycache__", ".git", ".hg", ".svn",
    ".pytest_cache", ".ruff_cache", ".mypy_cache", ".cache", ".vite",
    ".turbo", ".parcel-cache", ".nyc_output", ".venv", "venv",
    "coverage", "htmlcov", "logs", "log", "tmp", "temp", "test", "tests",
})
IGNORED_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db", ".gitignore", ".gitattributes", ".gdignore"})
IGNORED_SUFFIXES = (".pyc", ".pyo", ".pyd", ".log", ".tmp", ".temp", ".swp", ".swo",
                    ".bak", ".orig", ".rej", ".lock", ".pid", ".coverage", ".lcov")
BACKEND_WATCH_SUFFIXES = frozenset({
    ".py", ".sql", ".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".json",
    ".txt", ".ini", ".cfg", ".toml", ".yaml", ".yml", ".xml",
})


class FrontendBuildError(RuntimeError):
    def __init__(self, message, returncode=None, output=""):
        super().__init__(message)
        self.returncode = returncode
        self.output = output


def _normalise(path):
    try:
        return Path(path).resolve()
    except OSError:
        return Path(os.path.abspath(str(path)))


def _is_under(path, directory):
    try:
        path.relative_to(directory)
    except ValueError:
        return False
    return True


def _is_test_file(name):
    lower = name.lower()
    return (lower.startswith("test_") or lower.endswith("_test.py") or
            ".test." in lower or ".spec." in lower or lower == "conftest.py")


def _is_ignored_file_name(name):
    lower = name.lower()
    if name in IGNORED_FILE_NAMES or lower in IGNORED_FILE_NAMES:
        return True
    if lower == WATCHDOG_PATH.name.lower():
        return True
    if lower.endswith(IGNORED_SUFFIXES) or ".log." in lower:
        return True
    return name.endswith("~") or name.startswith(".#") or name.startswith("~$")


def _relative_parts(path, root):
    try:
        return path.relative_to(root).parts
    except ValueError:
        return None


def _backend_path_allowed(path, root):
    parts = _relative_parts(path, root)
    if not parts:
        return False
    if any(part.lower() in IGNORED_DIRECTORY_NAMES for part in parts[:-1]):
        return False
    name = parts[-1]
    if _is_ignored_file_name(name) or _is_test_file(name) or name.lower() == "server_address.py":
        return False
    if len(parts) >= 2 and parts[0].lower() == "admin" and parts[1].lower() == "assets":
        return False
    if root == _normalise(ADMIN_DIR) and len(parts) >= 2 and parts[0].lower() == "assets":
        return False
    return path.suffix.lower() in BACKEND_WATCH_SUFFIXES


def _backend_filename_allowed(path):
    name = path.name
    return (not _is_ignored_file_name(name) and not _is_test_file(name) and
            name.lower() != "server_address.py" and path.suffix.lower() in BACKEND_WATCH_SUFFIXES)


def _is_backend_path(path):
    path = _normalise(path)
    if path == WATCHDOG_PATH:
        return False
    for root in (SERVER_DIR, ADMIN_DIR, *WATCH_DIRS):
        root = _normalise(root)
        if _is_under(path, root):
            return _backend_path_allowed(path, root)
    return path in {_normalise(candidate) for candidate in WATCH_FILES} and _backend_filename_allowed(path)


def _is_frontend_path(path):
    path = _normalise(path)
    if path == WATCHDOG_PATH:
        return False
    root = _normalise(FRONTEND_DIR)
    parts = _relative_parts(path, root)
    if not parts:
        return False
    if any(part.lower() in IGNORED_DIRECTORY_NAMES for part in parts[:-1]):
        return False
    name = parts[-1]
    return not _is_ignored_file_name(name) and not _is_test_file(name)


def iter_backend_files():
    files = {}
    normalized_files = set()
    for path in WATCH_FILES:
        files[path] = path.read_bytes()
        normalized_files.add(_normalise(path))
    roots = []
    for root in (*WATCH_DIRS, ADMIN_DIR, SERVER_DIR):
        root_path = _normalise(root)
        if not root_path.is_dir() or any(_is_under(root_path, existing) for existing in roots):
            continue
        roots[:] = [existing for existing in roots if not _is_under(existing, root_path)]
        roots.append(root_path)
    for root in sorted(roots):
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            normalized = _normalise(path)
            if normalized in normalized_files:
                continue
            if _is_backend_path(normalized):
                files[path] = path.read_bytes()
                normalized_files.add(normalized)
    return files


def source_snapshot():
    files = iter_backend_files()
    if not files:
        raise RuntimeError("未找到服务代码")
    return files


def validate_sources(files):
    for path, content in files.items():
        if path.suffix.lower() == ".py":
            compile(content, str(path), "exec", dont_inherit=True)


def _output_text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    return ""


def build_frontend(cwd=None):
    directory = Path(cwd if cwd is not None else FRONTEND_DIR)
    if not directory.is_dir():
        raise FrontendBuildError(f"前端目录不存在：{directory}")
    try:
        completed = subprocess.run(
            list(FRONTEND_BUILD_COMMAND), cwd=str(directory), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            shell=(os.name == "nt"), check=False,
        )
    except OSError as error:
        raise FrontendBuildError(f"前端构建失败：无法启动 {FRONTEND_BUILD_COMMAND[0]}：{error}") from error
    stdout = _output_text(getattr(completed, "stdout", None))
    stderr = _output_text(getattr(completed, "stderr", None))
    output = stdout
    if stderr:
        if output and not output.endswith("\n"):
            output += "\n"
        output += stderr
    if completed.returncode != 0:
        message = f"前端构建失败，退出码 {completed.returncode}"
        if output:
            message += f"\n{output}"
        raise FrontendBuildError(message, returncode=completed.returncode, output=output)
    return output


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
    if port != SERVER_PORT:
        raise ValueError("服务端口必须与统一监听地址一致")
    if not port_is_free(port):
        raise RuntimeError(f"端口 {port} 已被占用，未启动服务")
    process = subprocess.Popen(
        [sys.executable, "-B", "-u", str(launcher)], cwd=SERVER_DIR,
        stdin=subprocess.DEVNULL, stdout=log_stream, stderr=subprocess.STDOUT,
        close_fds=True,
    )
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError(f"服务启动失败，退出码 {process.returncode}")
    logging.info("自动监听：服务进程已创建且仍存活 pid=%d；监听就绪以 Server listening on 为准",
                 process.pid)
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
        self.backend_changed = False
        self.frontend_changed = False
        self.lock = threading.Lock()

    def reload_if_due(self):
        with self.lock:
            if self.changed_at is None or time.monotonic() - self.changed_at < STABLE_SECONDS:
                return None
            backend_changed = self.backend_changed
            frontend_changed = self.frontend_changed
            self.changed_at = None
            self.backend_changed = False
            self.frontend_changed = False
        if not backend_changed and not frontend_changed:
            backend_changed = True
        if backend_changed:
            validate_sources(source_snapshot())
        if frontend_changed:
            logging.info("自动监听：前端源码已稳定，开始构建")
            try:
                build_frontend()
            except FrontendBuildError as error:
                logging.error("自动监听：%s；保留当前服务且未重启", error)
                return False
            except Exception as error:
                logging.error("自动监听：前端构建失败：%s；保留当前服务且未重启", error)
                return False
            logging.info("自动监听：前端构建成功，准备重启服务")
        else:
            logging.info("自动监听：代码已稳定，准备重载")
        self.stop()
        self.process = start_service(self.launcher, self.port, self.log_stream)
        return True

    def stop(self):
        if self.process is not None:
            process = self.process
            self.process = None
            stop_service(process)

    def on_any_event(self, event):
        if event.is_directory or event.event_type not in ("created", "modified", "deleted", "moved"):
            return
        backend_changed = False
        frontend_changed = False
        for name in (getattr(event, "src_path", ""), getattr(event, "dest_path", "")):
            if not name:
                continue
            if _is_backend_path(name):
                backend_changed = True
            if _is_frontend_path(name):
                frontend_changed = True
        if backend_changed or frontend_changed:
            with self.lock:
                if backend_changed:
                    self.backend_changed = True
                if frontend_changed:
                    self.frontend_changed = True
                self.changed_at = time.monotonic()


def watch_targets():
    targets = []

    def add(directory, recursive):
        path = _normalise(directory)
        if not path.is_dir():
            return
        for existing, existing_recursive in targets:
            if _is_under(path, existing) and (existing_recursive or path == existing):
                return
        targets[:] = [(existing, existing_recursive) for existing, existing_recursive in targets
                      if not (recursive and _is_under(existing, path))]
        targets.append((path, recursive))

    add(SERVER_DIR, True)
    add(ADMIN_DIR, True)
    for directory in WATCH_DIRS:
        add(directory, True)
    for path in WATCH_FILES:
        add(path.parent, False)
    add(FRONTEND_DIR, True)
    return targets


def watch(launcher, port, stop_path, log_stream):
    validate_sources(source_snapshot())
    reloader = ServiceReloader(launcher, port, log_stream)
    observer = Observer()
    for directory, recursive in watch_targets():
        observer.schedule(reloader, str(directory), recursive=recursive)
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
            for url in admin_urls(runtime, PORT):
                logging.info("管理后台地址（监听就绪后可访问，以 Server listening on 为准）：%s", url)
            logging.info("先启动模拟器并确认 adb devices 中设备状态为 device，再执行：adb -s <设备序列号> reverse tcp:53164 tcp:%d", PORT)
            logging.info("将 <设备序列号> 连同尖括号替换为 adb devices 显示的序列号。")
            logging.info("使用 adb -s <设备序列号> reverse --list 检查转发；设备重连后请重新检查。")
            logging.info("设备连接和转发不会产生服务日志；打开游戏发送请求后才会显示 HTTP 日志。")
            watch(launcher.resolve(), PORT, stop_path, sys.stdout)
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    main()
