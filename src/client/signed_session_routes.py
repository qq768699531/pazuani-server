"""Signed protocol routes for this business domain."""

from client import service, sessions
from client.network_response import NETWORK_RESPONSE_ID
from client.signed_result import business_error, UNHANDLED
from game import account_deletion, character_inventory, shop_limits


def dispatch(self, payload):
    if self.path == service.TOKEN_CREDENTIAL_PATH:
        if not all(isinstance(payload.get(name), str)
                   for name in ("verifier", "session_id", "user_id", "device_id")):
            raise ValueError("invalid test session request")
        session = service.TEST_SESSION_ID
        if payload["verifier"]:
            session = sessions.exchange(self.server.db, payload)
        data = {"session_id": session}
    elif self.path == service.ACCOUNT_DELETE_CHECK_PATH:
        user = service.parse_user_id(payload)
        data = {"isAccountDelete": account_deletion.pending(self.server.db, user)}
    elif self.path == service.ACCOUNT_DELETE_PATH:
        user = service.parse_user_id(payload)
        cancel = payload.get("is_delete_cancel")
        if type(cancel) is not bool:
            raise ValueError("expected is_delete_cancel boolean")
        if not sessions.change_deletion(self.server.db, user, payload, cancel):
            return business_error(self, NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE, "account_deletion_unavailable", "Account deletion unavailable")
        data = None
    elif self.path == service.ROOT_FLAG_UPDATE_PATH:
        data = {}
    elif self.path == service.ASSET_UPDATE_PATH:
        # 0x70C404 skips persistent RequestDownLoad when val01 is zero.
        assets = getattr(self.server, "resource_catalog", None)
        cache = getattr(assets, "cache", None)
        self.bundle_token = None
        if cache:
            user = service.parse_user_id(payload)
            device = payload["device_id"]
            # 仅在已验证的游戏会话中发布个人头像清单。重新登录从当前库存重建，独立于上次 GET。
            if sessions.active(self.server.db, user, device, payload["session_id"]):
                models = character_inventory.stock_avatar_models(self.server.db, user, self.server.character_catalog)
                self.bundle_token = cache.issue(user, device, map(assets.avatar_path, sorted(models)))
        data = {"val01": int(bool(self.bundle_token) or (assets is not None and assets.preload_quest_maps)),
                "val02": 0, **shop_limits.startup_limits()}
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
