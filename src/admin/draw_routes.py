"""Draw configuration and pool administration."""
from urllib.parse import parse_qs

from game import draw_pools, draw_settings as pools, gacha


PATHS = {
    "/admin/api/gacha-config",
    "/admin/api/gacha-kinds",
    "/admin/api/gacha-pools",
}


def pool_form(server, kind):
    eligible = set(gacha.eligible_ids(server.character_catalog, kind))
    return pools.pool_form(server.db, kind, eligible)


def read(server, parsed):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    with server.admin_lock:
        if parsed.path == "/admin/api/gacha-kinds":
            if query:
                raise ValueError("无效的卡池查询")
            catalog = server.character_catalog
            result = pools.gacha_kinds(
                server.db, set(gacha.pool_ids(catalog)), set(gacha.eligible_ids(catalog, "stepup")),
                {kind: set(gacha.eligible_ids(catalog, kind)) for kind in ("black", "silver")})
        else:
            if query and (set(query) != {"kind"} or len(query["kind"]) != 1):
                raise ValueError("无效的卡池查询")
            kind = query.get("kind", ["friend"])[0]
            catalog = server.character_catalog
            eligible = set(gacha.eligible_ids(catalog, kind))
            if parsed.path == "/admin/api/gacha-config":
                result = pools.gacha_config(server.db, kind, eligible=eligible)
            else:
                result = draw_pools.pools_for(server.db, kind)
                result["characters"] = [
                    {"id": key, "name": catalog[key]["param"]["em_name"], "star": catalog[key]["star_level"]}
                    for key in sorted(eligible)]
    return result


def edit(server, path, payload):
    fields = set(payload)
    if path == "/admin/api/gacha-kinds":
        with server.admin_lock:
            if fields == {"delete"}:
                kind = payload["delete"]
                draw_pools.delete_pool(server.db, kind)
                result = {"deleted": kind}
            elif fields in ({"title"}, {"title", "kind"}):
                kind = payload.get("kind", "stepup")
                if not isinstance(kind, str) or not isinstance(payload["title"], str):
                    raise ValueError("请检查卡池类型和标题")
                result = draw_pools.create_pool(server.db, payload["title"], kind)
            else:
                raise ValueError("invalid request fields")
    elif path == "/admin/api/gacha-pools" and fields in (
            {"kind", "expected", "changes"}, {"kind", "expected", "delete"}):
        kind = payload["kind"]
        if "delete" in payload and payload["delete"] is not True:
            raise ValueError("无效的删除请求")
        with server.admin_lock:
            eligible = set(gacha.eligible_ids(server.character_catalog, kind))
            result = pools.edit_pool(server.db, kind, payload["expected"],
                                     payload.get("changes"), eligible, delete="delete" in payload)
    elif path == "/admin/api/gacha-pools" and fields == {"kind", "entries", "revision"}:
        kind = payload["kind"]
        with server.admin_lock:
            eligible = set(gacha.eligible_ids(server.character_catalog, kind))
            result = draw_pools.save_pools(
                server.db, kind, payload["entries"], payload["revision"], eligible)
    elif path == "/admin/api/gacha-config" and fields - {"kind"} == {"changes", "expected"}:
        kind = payload.get("kind", "friend")
        with server.admin_lock:
            eligible = set(gacha.eligible_ids(server.character_catalog, kind))
            result = pools.update_gacha_config(
                server.db, payload["changes"], payload["expected"], kind, eligible=eligible)
    else:
        raise ValueError("invalid request fields")
    return result
