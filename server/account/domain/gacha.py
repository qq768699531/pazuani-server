"""Rules for local friend draws."""

import re

from .numeric_rules import MAX_CLIENT_INT


class RequestConflict(Exception):
    pass


def validate_draw(user_id, count, request_id):
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user id")
    if type(count) is not int or count not in (1, 10):
        raise ValueError("invalid draw count")
    if request_id is not None and (not isinstance(request_id, str)
                                   or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id)):
        raise ValueError("invalid local request id")


def allocate_serials(total, last_serial, count, capacity):
    if total + count > capacity or last_serial + count > MAX_CLIENT_INT:
        raise OverflowError("character inventory capacity exceeded")
    return range(last_serial + 1, last_serial + count + 1)
