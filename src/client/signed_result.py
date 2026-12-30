"""Distinct outcomes for signed route dispatch."""

import logging

import database.player
from client import service
from client.network_response import NETWORK_RESPONSE_ID
from game.raids import RaidFailure

RAID_CODES = {
    RaidFailure.DEFEATED: NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD,
    RaidFailure.ESCAPED: NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_ESCAPE,
    RaidFailure.CLOSED: NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END,
    RaidFailure.MISSING_TICKET: NETWORK_RESPONSE_ID.RETCODE_USEITEM_DONT_HAVE,
    RaidFailure.UNAVAILABLE: NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE,
}

RESPONDED = object()
UNHANDLED = object()


def require_save(handler, user_id):
    if database.player.supported_character(handler.server.db, user_id) is not None:
        return True
    handler.error_reason = "save_missing_or_tutorial_state_unsupported"
    handler.respond(409, {"error": "save unavailable"})
    return False


# INetBase._callback 先保存 ResponseHeader 再判断业务结果。HTTP 200 与业务拒绝可以同时成立。
# [原包枚举](../../docs/evidence/network_response_id.csv) 保留原拼写。不同页面对同一码可能重试、退出或回标题。
def business_error(handler, code, reason, description):
    handler.error_reason = reason
    logging.warning("Signed business error path=%s response_id=%d reason=%s",
                    handler.path.partition("?")[0], code, reason)
    handler.original_response(service.response(handler.server.original_config, {},
                                              response_id=code, description=description))
    return RESPONDED


def draw_material_error(handler, kind):
    # 余额变化后的旧页面请求沿用缺少道具的签名业务码，HTTP 保持成功。
    points = kind in ("friend", "limited_friend")
    message = "フレンドポイントが足りません！" if points else "アイテムが足りません！"
    return business_error(handler, NETWORK_RESPONSE_ID.RETCODE_USEITEM_DONT_HAVE, f"business_gacha_{kind}_2002", message)
