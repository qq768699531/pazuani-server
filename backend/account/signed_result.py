"""Distinct outcomes for signed route dispatch."""

import logging

import service

RESPONDED = object()
UNHANDLED = object()


def draw_material_error(handler, kind):
    # 测试兼容：余额变化后的旧页面请求沿用缺少道具的签名业务码，HTTP 保持成功。
    handler.error_reason = f"business_gacha_{kind}_2002"
    logging.info("Draw material unavailable kind=%s response_id=2002", kind)
    points = kind in ("friend", "limited_friend", "boss")
    message = "フレンドポイントが足りません！" if points else "アイテムが足りません！"
    handler.original_response(service.response(handler.server.original_config, {},
                                              response_id=2002, description=message))
    return RESPONDED
