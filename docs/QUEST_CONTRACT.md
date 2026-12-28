# 探索首次进入时的回包核对

核对对象为项目提供的 Android 6.3.0 arm64 客户端、内置首图和新存档。查阅了[原版帮助页](https://www.racjin.co.jp/pazani/help/c.html)，未找到探索首入的原服报文或接口说明。字段取自同版 `dump_project/Assembly-CSharp` 的公开模型，调用位置取自 `libil2cpp.so`，下表为 RVA。[签名测试](../tests/test_quest_contract.py)使用隔离 MySQL 和实际 HTTP 处理入口，检查最终 JSON，未以服务端内部字典代替回包。

## 首次进入的读取顺序

| 原版请求 | 回调和读取 | 新档检查 |
| --- | --- | --- |
| `request_quest_init` | INetReqQuestInit.callback 在 0x6C55E8 调 LitJson.JsonMapper.ToObject，读入 QuestInitParam。0x60E988 检查开放状态，0x60EA58 读地图编号，0x60EA7C 调 OneTimeInitQuestMap | 首图仅有 `map_id` 整数 1 和 `is_outside_period` 布尔 false |
| `request_user_item` | 独立请求，可与初始化并行。INetReqUserItems.callback 在 0x6A1744–0x6A1768 解析 UserItemResponse，存入 GlobalWork+0x50。0x6188C8 等待响应对象 | `user_items` 是数组，空库存也返回对象 |
| `request_battle_friend_list` | 0x60E8A8 构造非大首领助战请求，0x6A4768 解析 BattleFriendListResponse。0x60E2B4–0x60E3BC 从所选项的 `param` 读取好友号，正数时取 `equip.char_id` 和 `equip.awake_param.lv` | 逐字段核对 drawList、BattleFriendParam、FriendParam。单人行的好友号为 -1，有可显示的主将，后续请求的武将号和觉醒等级为 0 |
| `request_quest` | INetReqQuest.req 发送 `helper_id`、`help_chara_id`、`help_chara_awake`，0x6C584C 解析 QuestParam。0x6166F8–0x616788 为玩家和可见好友的主将加载立绘 | 核对 QuestParam、QuestPlayer、QuestMapObj、QuestMapMass、QuestSearchPoint 和可见 QuestFriend 的字段、类型及地图号。首图 128×128 格每种地形码均有唯一对应项，起点与玩家坐标一致 |

原包 StockChara.getModelId 在 0x6D750C–0x6D7548 先检查换装，再看觉醒模型，最后读基础模型。测试中未换装、无觉醒外观。GetSCharaFilePath 和 GetLCharaFilePath 在 0x73737C、0x7373EC 将协议模型号加一。慶次郎模型 0 与弁丸模型 4 分别对应资源 No_1 和 No_5。另用隔离换装配置检查本人和好友的显示模型，未遍历所有换装和觉醒组合。

## 哪些情况能排除

在相同活动时间、队伍和未移动的单人新档下，直接请求一次和重复进入的地图 JSON 相同。选好友时另核对助战行及同图好友，借用主将不会替换玩家自己的显示模型。没有发现这些样本中缺少上述字段、把布尔值发成整数或地图编号不一致的情况。

MyPageQuestTop.isLoad 在 0x61889C–0x618968 依次检查淡入淡出、道具回包、场景根对象、活动状态、静态网格完成标志和角色贴图缓存。静态网格来自地图 TextAsset。只有读取地图并完成建格后，0x70BF70 才写入该标志。此处没有根据助战或地图 JSON 补建网格的分支。服务端测试不能模拟 Unity 异步加载、异常和贴图缓存时序，相关设备现象另见[冷启动记录](QUEST_V63000.md#安卓冷启动限制)。

另一个独立风险在移动后与好友相遇时。MyPageQuestTop.update 跳表 0xDEC6AC 的第 26 项 CHECK_FRIEND 进入 0x60FEE8。只有 0x60FEF0 的 IsFriendExist 命中，才在 0x60FF08–0x60FF1C 按当前索引读取 `friend_step_param`。此时若列表为空会越界。0x611A60–0x611A88 按列表长度循环索引。首次加载的 isLoad 不读取这个列表，loadStart 加载的好友立绘取自 `quest_friend`。已修复[好友同格回包](QUEST_V63000.md#好友同格)，尚不能据此解释首次进图黑屏。

## 资源发布与回包一致性

- 0x73818C 生成三位数地图路径，0x738198 把地图号与 0x08000000 组合后请求资源。首页、初始化及地图查询均检查 HTTP 下载目录的同一条目。磁盘上的文件即使可解析，只要清单禁用，客户端也无法下载。切到下一图前也需要检查其发布情况。
- MyPageQuestTop.loadStart 在 0x616700–0x616724 对自己、0x616764–0x616788 对好友读取 equip 并调用 StockChara.getModelId 和 LoadLCharaTex。原先棋子的 model_id 固定为基础模型，与换装后的 equip 不一致。现在与本阵共用显示模型选择，基础模型留在 equip.param 内，协议转换只做一次。首页和初始化检查本人立绘，地图查询再检查本人及每个可见好友，避免返回无法下载的贴图。缺少资源时沿用探索不可用错误，不替换武将。
- [签名测试](../tests/test_quest_contract.py)复现了清单禁用地图仍有入口、换装后模型号不一致和缺立绘仍可进入。隔离清单只发布选定资源，这些失败条件不能当作首图现网缺资源的证据。

地图解析按 AssetBundle 的 mainAsset 读取本地 TextAsset。预下载文件在运行中被替换、GET 会返回 503 时，入口不会继续下发该地图或立绘。详见[预下载参数与加载时序](QUEST_PRELOAD_TRACE.md)。

## 助战选择期间更换地图

INetReqQuest.req 第 22–39 行只发送助战信息，未再提交初始化时拿到的地图号。服务端每次请求都会读取外部活动定义。若在选择助战期间更新地图，旧实现会把新地图对象发给已开始加载旧网格的客户端。现按存档记录最近一次开放的 quest_init 所选地图号。若 quest 查询时已换图，返回 2502，下一次初始化才采用新图。首页查看和其他玩家初始化都不会更新这条记录。[双存档签名测试](../tests/test_quest_maps.py)覆盖换图与重新初始化。此风险仅在地图更换时成立，无法解释地图固定的冷启动异常。

## 未解决的冷启动时序

另有一条可复现的首入失败路径。MyPageQuestTop_methods.txt 第 2928–2969 行的 loadStart 会请求玩家和可见好友的大立绘，loadEnd 才进入 drawInit。若已在地图上的好友更换了不可下载的立绘，此前 quest_init 成功后 request_quest 会整体返回 2502。现按助战列表的资源筛选原则仅列出可显示的好友，问候坐标与奖励按同一列表登记。本人立绘仍为必需资源。此为项目的显示处理规则，未推断原服如何处理缺失资源。[双账号签名回归](../tests/test_quest_contract.py)验证好友关系保留、缺图时不能领取其问候奖励、恢复后重新显示。这个条件只影响有缺图好友的地图。

在所核对的 arm64 直接调用中，只有 0x70BC94 调用 RequestLoadQuestMap。0x707078 的 IsLoadServerData 恒为真。通用 requestLoadData 的另外几处调用用于本阵和剧情背景。SystemIO.RequestDownLoad 维护磁盘缓存，加载协程才会写入内存资源表。未发现资源清单分类或首入参数可以触发地图提前建格的路径。静态核对无法排除未解析的动态调用，也无法证明上述修复消除了原有的冷启动异常。

## 好友同时进入地图

6.3.0 的 MyPageQuestTop.loadStart 读取好友立绘，0x60FF08 读取问候奖励。[双六同格流程](BOARD_FRIEND_STEPS.md)同样依赖好友和奖励数组。INetReqQuest 的 helper_id 和移动时的 help_user_id 标识借用的队长。

[双账号签名回归](../tests/test_quest_greetings.py)中，双方各自在写事务里读取自己的进度，再锁对方的棋盘资料或借用队伍时，可能有一方收不到响应。调整后，同一事务通过非锁定快照读取好友显示数据和借用队伍。助战资格、队长编号及觉醒等级仍须通过校验。本人进度、移动扣费、问候凭据和领奖仍走原写事务。此问题需要玩家请求重叠，与单人冷启动取图时的空引用有不同的触发条件。

引入开门与移动回执后，双人同时重新读图的测试曾有一方未收到回包。读图已持有本人存档锁，使用同一事务的非锁定快照判断是否需要清除旧回执，跳过不存在的移动记录和没有变化的好友坐标。实际变更仍在写事务中提交。双账号测试覆盖没有回执及双方都已请求移动预览后互借队长重进的情况。
