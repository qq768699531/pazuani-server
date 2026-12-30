"""Conditional GET for game resources and admin image previews."""


def send_content(handler, body, content_type, *, digest=None, headers=(), immutable=False):
    etag = f'"{digest}"' if digest is not None else None
    matched = etag is not None and any(
        tag.strip() in ("*", etag, "W/" + etag)
        for value in handler.headers.get_all("If-None-Match", [])
        for tag in value.split(",")
    )
    handler.send_response(304 if matched else 200)
    if etag:
        handler.send_header("ETag", etag)
    policy = "private, no-cache" if etag else "no-store"
    if immutable:
        policy = "private, max-age=31536000, immutable"
    handler.send_header("Cache-Control", policy)
    for key, value in headers:
        handler.send_header(key, value)
    if not matched:
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    if not matched:
        handler.wfile.write(body)
    handler.close_connection = True
