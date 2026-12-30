"""Count v63000 HTTP observations in selected client logs, without exporting raw requests.

An HTTP 200 can carry a signed error. Concurrent log lines have no shared
request ID, so the two counts cannot safely be paired or subtracted.
"""
import argparse
from collections import Counter, defaultdict
import glob
import json
from pathlib import Path
import re

from client import service, signed_dispatch
from client.network_response import NETWORK_RESPONSE_ID

REQUEST_PATHS = service.IMPLEMENTED_POST_PATHS | {service.VERSION_PATH, service.TEMPORARY_CREDENTIAL_PATH}


HTTP = re.compile(r'\bHTTP time=\S+ method=(GET|POST) path="([^"]+)" '
                  r'status=(\d{3}) handler=(version|signed_protocol)(?:\s|$)')
BUSINESS = re.compile(r'\bSigned business error path=(\S+) response_id=(\d+)\b')


def lines(patterns):
    seen = set()
    for pattern in patterns:
        files = sorted(glob.glob(pattern))
        if not files:
            raise FileNotFoundError(pattern)
        for name in files:
            path = Path(name).resolve()
            if path not in seen:
                seen.add(path)
                with path.open(encoding="utf-8-sig", errors="replace") as stream:
                    yield from stream


def summarize(records):
    get = REQUEST_PATHS - service.IMPLEMENTED_POST_PATHS
    enabled = get | signed_dispatch.OPEN_PATHS
    observed = set()
    http_errors = defaultdict(Counter)
    business = defaultdict(Counter)
    for line in records:
        match = HTTP.search(line)
        if match:
            method, path, status, handler = match.groups()
            if path not in (get if method == "GET" else service.IMPLEMENTED_POST_PATHS):
                continue
            if handler != ("version" if path == service.VERSION_PATH else "signed_protocol"):
                continue
            if status == "200":
                observed.add(path)
            else:
                http_errors[path][status] += 1
            continue
        match = BUSINESS.search(line)
        if match and match[1] in REQUEST_PATHS:
            path, code = match.groups()
            try:
                name = NETWORK_RESPONSE_ID(int(code)).name
            except ValueError:
                name = "UNKNOWN"
            business[path][f"{code} {name}"] += 1
    return dict(routes=len(REQUEST_PATHS), enabled=len(enabled),
                observed_200=len(observed & enabled), unobserved_200=sorted(enabled - observed),
                closed_200=sorted(observed - enabled), http_errors=dict(http_errors),
                business_errors=dict(business))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", help="Client validation logs or quoted glob patterns")
    args = parser.parse_args()
    print(json.dumps(summarize(lines(args.logs)), indent=2, sort_keys=True))
