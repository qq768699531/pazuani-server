"""统一服务监听地址。"""

from urllib.parse import urlsplit


SERVER_URL = urlsplit("http://127.0.0.1:53184")
if SERVER_URL.hostname is None or SERVER_URL.port is None:
    raise ValueError("服务器 URL 必须包含主机和端口")
SERVER_HOST = SERVER_URL.hostname
SERVER_PORT = SERVER_URL.port
