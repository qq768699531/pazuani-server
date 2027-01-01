"""the Android UnityProxy callback boundary only."""
import json

from game import mobage_account
from client import mobage_bank, mobage_extras, sessions
from game import account_deletion, numeric_rules

PATH = "/~app03/MobageSDK"
LOGIN = {"CheckLoginStatus", "LoginDialog"}
LOGOUT = {"Logout", "ForceLogout"}
SINGLE = {"GetCurrentUser", "GetUser"}
MULTIPLE = {"GetUsers", "GetFriends", "GetFriendsWithGame"}
BANK = {name.split(".")[-1]: name for name in mobage_bank.ACTIONS}
BANK.update(getBalance=mobage_bank.BALANCE, ContinueTransaction=mobage_bank.CONTINUE)


def callback(name, value=""):
    return {"callback": name, "message": value if isinstance(value, str) else json.dumps(value)}


def users(db, action, profile, argument):
    user = profile["user_id"]
    args = json.loads(argument or "{}")
    if not isinstance(args, dict):
        raise ValueError("invalid user query")
    if action in SINGLE:
        keys = [user if action == "GetCurrentUser" else args.get("userId")]
    elif action == "GetUsers":
        keys = args.get("userIds")
        if not isinstance(keys, list):
            raise ValueError("invalid user list")
    else:
        keys = None
    if keys is not None and any(not isinstance(key, str) for key in keys):
        raise ValueError("invalid user list")
    entries = [dict(id=key, nickname=name, displayName=name, hasApp=has_save,
                    thumbnailUrl="", isVerified=False)
               for key, name, has_save in mobage_account.profiles(db, user, keys)]
    if action in SINGLE:
        return callback("OnGetUserCompleteSuccess", entries[0])
    start, count = args.get("OptStart", 0), args.get("OptCount", len(entries))
    if any(type(n) is not int or n < 0 for n in (start, count)):
        raise ValueError("invalid pagination")
    return callback("OnGetUsersCompleteSuccess", dict(entry=entries[start:start+count], startIndex=start,
                                                     itemsPerPage=count, totalResults=len(entries)))


def dispatch(db, data):
    action = data.get("action")
    argument = data.get("argument", "")
    if not isinstance(action, str) or not isinstance(argument, str):
        raise ValueError("invalid SDK request")
    device, session = data.get("device_id"), data.get("session_id")
    if action == "UpdateNickname":
        if set(data) != {"action", "device_id", "session_id", "argument"}:
            raise ValueError("invalid nickname request")
        return {"nickname": mobage_account.rename(db, device, session, argument)}
    bank = BANK.get(action, action)
    error = "addLoginListenerError"
    try:
        if action == "LoginProxyLoginCancel":
            return callback("addLoginListenerCancel")
        if action == "LoginProxyLoginRequired":
            return callback("addLoginListenerRequied")
        if action == "LoginProxyLoginError":
            raise LookupError("login failed")
        if action in LOGIN or action == "LoginProxyLoginComplete":
            default = numeric_rules.load_home_menu(db)["initial_display_name"]
            if "user_id" in data:
                raise ValueError("SDK login cannot select another account")
            account_deletion.expire_device(db, device)
            profile = mobage_account.login(db, device, default)
            return {**callback("addLoginListenerComp", profile["user_id"]), **profile}
        if action in LOGOUT:
            error = "LogoutCancel"
            mobage_account.logout(db, device, session)
            return callback("LogoutComp")
        if action == "AuthorizeToken":
            error = "AuthorizeTokenError"
        elif action in SINGLE:
            error = "OnGetUserCompleteError"
        elif action in MULTIPLE:
            error = "OnGetUsersCompleteError"
        elif bank == mobage_bank.BALANCE:
            error = "OnGetBalanceError"
        elif bank in mobage_bank.ACTIONS or action == "CreateTransaction":
            error = ("TransactionWithDialogCompleteError" if bank in mobage_bank.DIALOG
                     or action == "CreateTransaction" else "TransactionCompleteError")
        elif action in mobage_extras.ACTIONS:
            profile = mobage_account.profile(db, device, session) if session else None
            return mobage_extras.handle(action, profile)
        else:
            return None
        profile = mobage_account.profile(db, device, session)
        if action == "AuthorizeToken":
            return callback("AuthorizeTokenSuccess", sessions.verifier(session))
        if action in SINGLE or action in MULTIPLE:
            return users(db, action, profile, argument)
        if action == "CreateTransaction":
            # Only game create_bill_* routes can issue a purchase receipt.
            raise LookupError("order required")
        return mobage_bank.handle(db, profile["user_id"], bank,
                                  {"transaction_id": data.get("transaction_id", argument)})
    except (ValueError, LookupError, RecursionError):
        return callback(error, {"code": 400, "description": "Request unavailable"})
