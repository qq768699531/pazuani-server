"""Dispatch decoded signed requests without altering response handling."""

import service
import signed_character_routes
import signed_player_routes
import signed_session_routes
import signed_story_routes
import simulated_routes
from signed_result import UNHANDLED


def dispatch(handler, payload):
    if handler.path in simulated_routes.PATHS:
        return simulated_routes.dispatch(handler, payload)
    for route in (signed_session_routes, signed_character_routes, signed_player_routes, signed_story_routes):
        result = route.dispatch(handler, payload)
        if result is not UNHANDLED:
            return result
    return service.save_request(
        handler.server.db, handler.path, payload, handler.server.character_catalog,
        getattr(handler.server, "tutorial_definitions", None))
