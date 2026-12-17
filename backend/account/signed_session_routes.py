"""Signed protocol routes for this business domain."""

import service
import shop_limits
from signed_result import RESPONDED, UNHANDLED


def dispatch(self, payload):
    if self.path == service.TOKEN_CREDENTIAL_PATH:
        if not all(isinstance(payload.get(name), str)
                   for name in ("verifier", "session_id", "user_id", "device_id")):
            raise ValueError("invalid test session request")
        data = {"session_id": service.TEST_SESSION_ID}
    elif self.path == service.ROOT_FLAG_UPDATE_PATH:
        data = {}
    elif self.path == service.ASSET_UPDATE_PATH:
        data = {"val01": 0, "val02": 0, **shop_limits.startup_limits()}
    elif self.path == service.FINISH_ASSET_UPDATE_PATH:
        if (not all(isinstance(payload.get(name), str)
                    for name in ("session_id", "user_id", "device_id", "ver_code"))
                or any(type(payload.get(name)) is not int
                       or not -(2 ** 31) <= payload[name] < 2 ** 31
                       for name in ("val00", "val01", "val02", "val03"))):
            raise ValueError("session_id, user_id, device_id, ver_code must be strings; val00-val03 must be 32-bit integers")
        # 服务仅确认收到，原服务对更新状态的处理未知。
        data = None
    else:
        return UNHANDLED
    return data
