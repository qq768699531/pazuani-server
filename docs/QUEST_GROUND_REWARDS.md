# 探索地面的友情点和不可思议神符

[巴哈姆特的探索技能整理](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)记录探索可获得神符，未给出地图位置或数量。本次只处理已配置的地图对象，未向内置 50 图添加物品，未推定技能倍率。

## Android 6.3.0 依据

- `dump.cs` 第 52152–52156 行区分 FRIEND_POINT（18）、YOUMAFU（21）和 FUKASIGINA_SINPU（22）。MyPageQuestTop.CheckObj 在 0x613CBC–0x613CD4 按对象类型减一查询 0xDEC758。类型 13 至 23 都走地面物品分支。0x6103CC–0x61040C 标记物品、加类别 5 的探索点并显示 GetItemText 的结果。
- QuestMapObjWork.GetItemText 的 0xDEC65C 跳表将 18 和 22 分别导向 0x60C61C、0x60C480。它们取消息索引 924、928，对应原包日文 `mypage_msg.txt` 第 925、929 行。两者均在 0x60C6F4 从 QuestMapObj+0x20 读取 param1 作为数量。21 对应另一行妖魔符，尚无匹配的项目库存定义，继续关闭。
- INetReqQuestUserUpdate 同时发坐标和物品参数。原包只有部分物品会在当前地图直接更新显示，0x610448–0x61046C 的即时显示分支没有 18 和 22。库存以之后的首页、抽取面板或道具请求为准。

## 服务端结算

服务端按坐标查找物品，以地图配置数量一次入账。友情点沿用现有上限 99999。神符沿用[神符抽取的项目映射](GUIDE_030.md)，目前库存编号 17。地图对象类型 22 和库存编号 22（黑卷）不可混用。库存冲突或溢出时拒绝移动并回滚。拾取后的重发、原路返回和其他玩家的存档互不影响。见[签名回归](../tests/test_quest_ground_rewards.py)。
