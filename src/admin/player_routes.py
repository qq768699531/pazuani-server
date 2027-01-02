"""Player administration, including save and inventory edits."""
import re
from urllib.parse import parse_qs

from game import account_deletion, inventory_edits as inventory, player_edits as player, player_operations, tutorial
from . import atlas


READ = {
    "/admin/api/operator-players",
    "/admin/api/player-operation",
    "/admin/api/friends",
    "/admin/api/player",
    "/admin/api/player-formation",
    "/admin/api/player-instances",
    "/admin/api/player-state",
    "/admin/api/player-tutorial",
    "/admin/api/players",
}


WRITE = {
    "/admin/api/player-operation",
    "/admin/api/mail-edit",
    "/admin/api/player",
    "/admin/api/player-formation",
    "/admin/api/player-instance",
    "/admin/api/player-section",
    "/admin/api/player-tutorial",
    "/admin/api/player-withdraw-deletion",
}


def read(server, parsed):
    query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    if parsed.path == "/admin/api/operator-players":
        if set(query) != {"search"} or len(query["search"]) != 1:
            raise ValueError("invalid search")
        return player_operations.search(server.db, query["search"][0])
    if parsed.path == "/admin/api/players":
        allowed = {"search", "page", "page_size", "sort", "desc", "character_id"}
        if (set(query) - allowed - atlas.range_fields("character_id") or any(len(values) != 1 for values in query.values())
                or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
            raise ValueError("invalid query")
        return player.list_players(
            server.db, query.get("search", [""])[0], int(query.get("page", ["1"])[0]),
            atlas.page_size(query, player.PAGE_SIZE),
            **atlas.list_options(query, intervals=("character_id",), character_id=(0, 2147483647)))
    if parsed.path in {"/admin/api/friends", "/admin/api/player", "/admin/api/player-state",
                       "/admin/api/player-operation"}:
        if set(query) != {"id"} or len(query["id"]) != 1:
            raise ValueError("invalid query")
        user = query["id"][0]
        if parsed.path == "/admin/api/player-operation":
            return player_operations.target(server.db, user)
        if parsed.path == "/admin/api/friends":
            return player.friend_detail(server.db, user)
        if parsed.path == "/admin/api/player":
            return player.player_detail(server.db, user)
        return player.player_state(server.db, user)
    allowed = {"id", "page"} if parsed.path.endswith("instances") else {"id"}
    if (not {"id"} <= set(query) <= allowed or any(len(values) != 1 for values in query.values())
            or not re.fullmatch(r"[0-9]{1,10}", query.get("page", ["1"])[0])):
        raise ValueError("invalid player query")
    if parsed.path.endswith("instances"):
        result = inventory.instances(server.db, query["id"][0], int(query.get("page", ["1"])[0]))
    elif parsed.path.endswith("formation"):
        result = inventory.formation(server.db, query["id"][0])
    else:
        result = tutorial.editable_state(server.db, query["id"][0])
    return result


def edit(server, path, payload):
    if path == "/admin/api/player-operation":
        return player_operations.apply(server.db, payload)
    fields = set(payload)
    if path == "/admin/api/player-withdraw-deletion" and fields == {"user_id", "expected"}:
        account_deletion.withdraw(server.db, payload["user_id"], payload["expected"])
        result = {"updated": 1}
    elif path == "/admin/api/player" and fields == {"user_id", "changes"}:
        player.update_player(server.db, payload["user_id"], payload["changes"])
        result = {"updated": 1}
    elif path == "/admin/api/player-section" and fields == {"user_id", "section", "changes", "expected"}:
        result = player.update_section(server.db, payload["user_id"],
            payload["section"], payload["changes"], payload["expected"])
    elif path == "/admin/api/mail-edit" and fields == {"user_id", "uid", "changes", "expected"}:
        result = player.update_mail(server.db, payload["user_id"],
            payload["uid"], payload["changes"], payload["expected"])
    elif path == "/admin/api/player-instance" and fields == {"user_id", "char_id", "serial_no", "changes", "expected"}:
        result = inventory.update_instances(server.db, payload["user_id"], [
            {key: value for key, value in payload.items() if key != "user_id"}])["instances"][0]
    elif path == "/admin/api/player-formation" and fields == {"user_id", "changes", "expected"}:
        result = inventory.update_formation(
            server.db, payload["user_id"], payload["changes"], payload["expected"])
    elif path == "/admin/api/player-tutorial" and fields == {"user_id", "changes", "expected", "confirmed_complete"}:
        result = tutorial.update_tutorial(
            server.db, payload["user_id"], payload["changes"], payload["expected"], payload["confirmed_complete"])
    else:
        raise ValueError("invalid request fields")
    return result
