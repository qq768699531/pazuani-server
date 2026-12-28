# 双六同格奖励与免费重掷

[2024 年第 71 回双六的玩家记录](https://note.com/4ramak1/n/nafc99a29647f)提到，活动棋盘显示已参加的好友，停在好友所在格时，除该格的效果还会取得奖励。另有可以免费再掷骰子的格子。记录没有给出同格奖励表或断线恢复策略。

## Android 6.3.0 的处理

地址来自项目提供的 ARM64 版本。字段见同版 `dump.cs` 的 `SugorokuFriend`、`FriendStepParam`、`SugorokuParam` 与 `MyPageSugorokuTop.Step`。

1. `MyPageSugorokuTop.CheckFriendExist`（0x642FD4–0x643074、0x64326C）按落点匹配棋子，选中第一个仍显示的同格好友。经过起点仍有步数时不触发这项检查（0x640AAC–0x640AC4）。不比较好友的圈数。
2. 0x641954–0x641988 直接按索引读取 `friend_step_param` 并显示 `name`。此时返回空数组会越界。0x6410D8–0x641148 将奖励的 `uid` 加入列表。0x64171C–0x6417CC 按 `isAnitama`、`isMoney`、`num` 更新界面，奖励索引到达数组末尾后归零。
3. `INetReqSugorokuUserUpdate.req`（0x6C49FC–0x6C4A30）将 `friendStepItemIdList` 序列化为 JSON 字符串。0x641250–0x641268 在收到更新回复后清空列表。同一次停留只记录一个奖励，多个好友在同一格不会叠加。
4. 第 4 格的效果是 `AGAIN_DICE_THROW`。第 13 步的效果跳表 0xDEC98E 将类型 7 转至 0x641FC8，直接调用 `CreateDiceThrowTask(true)`。下一次通信是只带活动编号的 `sugoroku_dice_throw_again`，并不先提交第 4 格的 `sugoroku_user_update`。重新进棋盘时，0x646B2C–0x646BF0 先检查 `dice_throw_flag`，然后才检查 `move_cnt`。

## 项目规则

同格奖励暂用与棋盘赠礼相同的 20 两，奖励编号 1。好友格子的判定使用服务端上次下发给玩家的棋盘，因此看盘后其他玩家移动不会改变当前落点奖励。只为停下的玩家增加余额，不扣好友的钱。客户端提交的编号不能改变奖励数额。

普通落点与同格奖励一起入账。免费重掷请求必须能按已保存的骰子或通过起点后的剩余步数到达第 4 格。服务器在一次事务中确认位置、结算本格同格奖励并保存免费骰子点数，重复请求读取相同点数，断线再进入也能继续。免费重掷与普通落点间没有清空奖励列表的请求，所以下次提交允许带回第 4 格的编号，已经结算的部分不再计入金额。若两个落点都有好友，可以收到同一编号两次。过圈、落点和剩余步数仍需通过验证。

[同格签名回归](../tests/test_board_friend_steps.py)使用两个独立存档，覆盖同格叠加、跳过起点、重掷先行、伪造或重复编号及重放。[棋盘签名回归](../tests/test_board_events.py)核对重掷前后斗志、点数和断线续掷。
