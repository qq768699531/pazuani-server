"""UnityProxy 的测试兼容行为。仅模拟回调，不投递推送、不联网或写入第三方数据。"""
import json


# UnityProxy 的初始化、监听器注册和无回调 UI 操作。
_NO_CALLBACK = {
    "Initialize", "initialize", "LoginListener", "addPlatformListener",
    "ResetLoginDialog", "dismissLoginDialog", "registerForRemoteNotification",
    "setDashboardObserver", "removeDashboardObserver", "showBankUiWithoutCallback",
    "showBalanceButton", "hideBalanceButton", "JPshowCommunityButton",
    "JPhideCommunityButton", "hideAdIconListView", "showAdIconListView",
    "showAdOfferwall", "showAdPopupDialog", "getLastAdIconListView",
    "getLastAdOfferwall", "getLastAdPopDialog", "getActivity", "setActivity",
    "handleIntent", "addBalanceButton", "onSplashComplete", "setupLoginDialog", "LoginProxySplashComplete",
}

# UnityProxy$27、$28、$31、$32、$37 传给 OnDialogComplete 的原始消息。
_DIALOGS = {
    "showCommunityUI": "showCommunityUI",
    "showBankUi": "showBankUi :onDismiss",
    "openDocument": "openDocument.onDismiss()",
    "JPshareMessage": "shareMessage.onDismiss()",
    "openUserProfile": "openUserProfile.onDismiss()::onSuccess",
}

_EMPTY_PAGE = '{"entry":[],"startIndex":0,"itemsPerPage":0,"totalResults":0}'
_UNAVAILABLE = '{"code":404,"description":"Unavailable in test environment"}'
_REPLIES = {
    "GetMarketCode": ("", "0"),
    "isKR": ("", "false"),
    "GetvcNameStr": ("GetvcNameStr", "モバコイン"),
    "onDashboardOpen": ("OnDashboardOpen", ""),
    "onDashboardDismiss": ("OnDashboardDismiss", ""),
    "openPlayerInviter": ("OnPlayerInviterDismiss", ""),
    "openUpgradeDialog": ("OnOpenUpgradeDialogDismiss", ""),
    "CheckBlacklist": ("OnCheckBlacklistCompleteSuccess", "{,{start::0}{count::0}{total::0}}"),
    "CheckProfanity": ("OnCheckProfanityCompleteSuccess", "false"),
    "GetEntries": ("OnGetEntriesCompleteSuccess", "{}"),
    "UpdateEntries": ("OnUpdateEntriesCompleteSuccess", ""),
    "DeleteEntries": ("OnDeleteEntriesCompleteSuccess", ""),
    "textdataJPGetEntries": ("OnTextDataGetEntriesCompleteSuccess", "[]"),
    "textdataJPCreateEntries": ("OnTextDataCreateEntriesCompleteError", _UNAVAILABLE),
    "textdataJPUpdateEntries": ("OnTextDataUpdateEntriesCompleteSuccess", ""),
    # UnityProxy$43 删除也使用更新回调。
    "textdataJPDeleteEntries": ("OnTextDataUpdateEntriesCompleteSuccess", ""),
    "getAllLeaderboards": ("OnGetAllLeaderBoardsCompleteSuccess", _EMPTY_PAGE),
    "getLeaderboards": ("OnGetLeaderBoardsCompleteSuccess", _EMPTY_PAGE),
    "getFriendsScoresList": ("OnGetFriendScorelistCompleteSuccess", _EMPTY_PAGE),
    "getTopScoresList": ("OnGetTopScorelistCompleteSuccess", _EMPTY_PAGE),
    "getLeaderboard": ("OnGetLeaderBoardCompleteError", _UNAVAILABLE),
    "getScore": ("OnGetScoreCompleteError", _UNAVAILABLE),
    "updateCurrentUserScore": ("OnUpdateUserScoreCompleteError", _UNAVAILABLE),
    "deleteCurrentUserScore": ("OnDeleteUserScoreCompleteSuccess", ""),
    "GetItem": ("GetItemCompleteError", _UNAVAILABLE),
    "sendCustomEvent": ("OnSendCustomEventSuccess", ""),
    "getPushEnabled": ("OnPushGetEnableCompleteSuccess", "false"),
    "setPushEnabled": ("OnPushSetEnableCompleteSuccess", ""),
    "getNumberOfOfferwallAds": ("OnGetNumberOfAdsSuccess", "0"),
    "loadAd": ("OnFailedToReceiveAd", "1"),
    "loadAdIconListView": ("OnFailedToReceiveAd", "1"),
    "loadAdOfferwall": ("OnFailedToReceiveAd", "1"),
}
ACTIONS = frozenset(_NO_CALLBACK | _DIALOGS.keys() | _REPLIES.keys() | {"PushSend"})


def handle(action, data, profile):
    """广告对象名称由客户端绑定。模拟推送只返回空载荷，不读取消息或凭据。"""
    if action in _NO_CALLBACK:
        callback, message = "", ""
    elif action in _DIALOGS:
        callback, message = "OnDialogComplete", _DIALOGS[action]
    elif action == "PushSend":
        if profile is None:
            callback, message = "OnPushSendCompleteError", _UNAVAILABLE
        else:
            callback = "OnPushSendCompleteSuccess"
            message = json.dumps({"senderId": profile["user_id"], "published": "",
                                  "payload": {"message": "", "style": "normal", "extras": {}}})
    else:
        callback, message = _REPLIES[action]
    return {"callback": callback, "message": message}
