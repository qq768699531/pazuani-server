"""Bind SDK credentials to the device that sent the game request."""

import hmac

from game import account_deletion, mobage_account

def verifier(session):
    return hmac.digest(session.encode(), b"AuthorizeToken", "sha256").hex()


def _game_session(session, device):
    return hmac.digest(session.encode(), b"game:" + device.encode(), "sha256").hex()


def exchange(path, payload):
    # SDK and Unity device identifiers differ. Bind the game session to both
    # the live SDK login and the device sent by NetworkManager.SendVerifier.
    for session in mobage_account.sessions(path, payload["user_id"]):
        if hmac.compare_digest(verifier(session).encode(), payload["verifier"].encode()):
            return _game_session(session, payload["device_id"])
    raise ValueError("invalid verifier")


def active(path, user, device, session_id):
    return any(hmac.compare_digest(_game_session(session, device).encode(), session_id.encode())
               for session in mobage_account.sessions(path, user))


def change_deletion(path, user, payload, cancel):
    def matches(session):
        return hmac.compare_digest(_game_session(session, payload["device_id"]).encode(),
                                   payload["session_id"].encode())

    return account_deletion.request(path, user, cancel, matches)
