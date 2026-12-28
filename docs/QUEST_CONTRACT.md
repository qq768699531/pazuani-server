# 探索首次进入时的回包核对

核对对象为项目提供的 Android 6.3.0 arm64 客户端、内置首图和新存档。查阅了[原版帮助页](https://www.racjin.co.jp/pazani/help/c.html)，未找到探索首入的原服报文或接口说明。字段取自同版 `dump_project/Assembly-CSharp` 的公开模型，调用位置取自 `libil2cpp.so`，下表为 RVA。[签名测试](../tests/test_quest_contract.py)使用隔离 MySQL 和实际 HTTP 处理入口，检查最终 JSON，未以服务端内部字典代替回包。

## 首次进入的读取顺序

| 原版请求 | 回调和读取 | 新档检查 |
| --- | --- | --- |
| `request_quest_init` | INetReqQuestInit.callback 在 0x6C55E8 调 LitJson.JsonMapper.ToObject，读入 QuestInitParam。0x60E988 检查开放状态，0x60EA58 读地图编号，0x60EA7C 调 OneTimeInitQuestMap | 首图仅有 `map_id` 整数 1 和 `is_outside_period` 布尔 false |
| `request_user_item` | 独立请求，可与初始化并行。INetReqUserItems.callback 在 0x6A1744–0x6A1768 解析 UserItemResponse，存入 GlobalWork+0x50。0x6188C8 等待响应对象 | `user_items` 是数组，空库存也返回对象 |
| `request_battle_friend_list` | 0x60E8A8 构造非大首领助战请求，0x6A4768 解析 BattleFriendListResponse。0x60E2B4–0x60E3BC 从所选项的 `param` 读取好友号，正数时取 `equip.char_id` 和 `equip.awake_param.lv` | 逐字段核对 drawList、BattleFriendParam、FriendParam。单人行的好友号为 -1，有可显示的主将，后续请求的武将号和觉醒等级为 0 |
| `request_quest` | INetReqQuest.req 发送 `helper_id`、`help_chara_id`、`help_chara_awake`，0x6C584C 解析 QuestParam。0x6166F8–0x616788 为玩家和可见好友的主将加载立绘 | 核对 QuestParam、QuestPlayer、QuestMapObj、QuestMapMass、QuestSearchPoint 和可见 QuestFriend 的字段、类型及地图号。首图 128×128 格每种地形码均有唯一对应项，起点与玩家坐标一致 |

原包 StockChara.getModelId 在 0x6D750C–0x6D7548 先检查换装，再看觉醒模型，最后读基础模型。测试中未换装、无觉醒外观。GetSCharaFilePath 和 GetLCharaFilePath 在 0x73737C、0x7373EC 将协议模型号加一。慶次郎模型 0 与弁丸模型 4 分别对应资源 No_1 和 No_5。这里核对了选中主将字段及资源存在性，未验证所有换装和觉醒组合。

## 哪些情况能排除

在相同活动时间、队伍和未移动的单人新档下，直接请求一次和重复进入的地图 JSON 相同。选好友时另核对助战行及同图好友，借用主将不会替换玩家自己的显示模型。没有发现这些样本中缺少上述字段、把布尔值发成整数或地图编号不一致的情况。

MyPageQuestTop.isLoad 在 0x61889C–0x618968 依次检查淡入淡出、道具回包、场景根对象、活动状态、静态网格完成标志和角色贴图缓存。静态网格来自地图 TextAsset。只有读取地图并完成建格后，0x70BF70 才写入该标志。此处没有根据助战或地图 JSON 补建网格的分支。服务端测试不能模拟 Unity 异步加载、异常和贴图缓存时序，相关设备现象另见[冷启动记录](QUEST_V63000.md#安卓冷启动限制)。

另一个独立风险在移动后与好友相遇时。MyPageQuestTop.update 跳表 0xDEC6AC 的第 26 项 CHECK_FRIEND 进入 0x60FEE8。只有 0x60FEF0 的 IsFriendExist 命中，才在 0x60FF08–0x60FF1C 按当前索引读取 `friend_step_param`。此时若列表为空会越界。0x611A60–0x611A88 按列表长度循环索引。首次加载的 isLoad 不读取这个列表，loadStart 加载的好友立绘取自 `quest_friend`。已修复[好友同格回包](QUEST_V63000.md#好友同格)，尚不能据此解释首次进图黑屏。
