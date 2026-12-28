"""Distinct outcomes for signed route dispatch."""

import logging

from game.network_response import NETWORK_RESPONSE_ID
from game import service

RESPONDED = object()
UNHANDLED = object()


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
