# 探索地图预下载与内存加载

核对项目提供的 Android 6.3.0 arm64 `libil2cpp.so`、同版 `dump.cs` 的 SystemIO 与 QuestMapWork。下列数字为 RVA。[Unity 的异步建包说明](https://docs.unity3d.com/ru/current/ScriptReference/AssetBundle.LoadFromMemoryAsync.html)与[卸载说明](https://docs.unity3d.com/ja/current/ScriptReference/AssetBundle.Unload.html)用于核对 API 语义，具体分支来自原包。

## 2026-12-30 原版建图逻辑复验

在项目专用 PazuA 还原 `clean19`，安装包与既有 `MobageSDK-startup-fix.apk` 的 SHA-256 相同。登录桥接和接口地址用于隔离验证。解包后整个 ARM64 `libil2cpp.so` 与用户提供的原包逐字节相同，SHA-256 为 `b2e1d02cbf15316012ac8569f7a034b02e65fec3f8111f676af57b3e98ccb1cb`。本次未安装或修改 APK。独立 MySQL 8 核对 7547 条资料无身份差异，使用已完成教学的测试档。教程清单 43 行，正式资源清单 74 行。

| 阶段 | 原包和隔离服记录 |
| --- | --- |
| 标题至本阵 | `request_exec_asset_update` 传回 `val01=0, val02=0`，本阵和进入探索前的 `request_mypage` 均返回 `quest_id=1`。 |
| 首次点探索 | `request_quest_init` 仅返回 `map_id=1`、`is_outside_period=false`，与 `QuestInitParam` 的 int 和 bool 一致。`QuestMap/map_001.assetbundle` 实际 GET 一次，HTTP 200。 |
| 助战选择前 | 同一进程 6737 的 Unity 日志在设备时间 1798613603.431 报 `OneTimeInitMap.MoveNext` 空引用，1798613603.452 才报 `CreateFromMemory is successe`。两条记录相差 21 毫秒。此时尚未关闭助战说明窗。 |
| 确认出战 | 关闭说明、选择无助战并确认后才发 `request_quest`。服务端两次探索请求间隔约 73 秒。后一次返回 `QuestParam` 定义的全部 14 个顶层字段，活动号与地图号均为 1，起点为 (36,101)。仍然黑屏。 |

日志时差按各自时钟计算，快照中的设备时间与服务器不同步。证据位于 `artifacts/duo19` 下的 `server105d.log`、`quest105-trace.log`、A105pre、A105after、A105direct 和 A105held。结束后已恢复实测前的项目快照。

这排除了最后一份 `request_quest` 回包缺少顶层字段引起**首次取图空引用**的假设。后续回包不能重启已经退出的建图协程。`MyPageQuestInit.update` 在 0x60E988 读取开放状态，正常与战斗返回分支最终在 0x60EA58 读取地图号，在 0x60EA7C 发起初始化。`MyPageDirector.update` 在 0x5C9530 和 0x5C9CA0 读取的全局活动号用于守卫伤害及战败上报。静态调用中 `GetQuestMapLocalFilePath` 只由 0x73818C 引用，`RequestLoadQuestMap` 只由 0x70BC94 引用。未发现更早、可由服务端触发的入内存路径。没有据此排除未解析的动态调用，也没有将首次黑屏列为修复完成。

## 启动参数与清单

`INetExecAssetListUpdate` 发送 ver_code、dl_status、type_device。回包中 val01 是数据更新标志，val02 是文本更新标志。0x6C80DC–0x6C80E4 判断 val01 是否非零。0x70C364–0x70C38C 保存结果，强制下载另行覆盖。0x70C404 在标志为零时跳过 RequestDownLoad，0x70C454–0x70C460 仍单独传递强制下载标志。0x6FFCDC–0x6FFD40 遍历清单各类别，根据第三列的资源类型选择下载分支。类别号不会触发地图建格。

项目原先忽略清单中的地图并固定返回 val01=0。现在仅在清单明确登记了有效的探索预下载包时启用数据更新检查。值 1 表示允许检查，更新范围是当前清单，单个包仍按客户端缓存和版本判定。项目未给默认清单添加地图。此前隔离环境的 serve12 也曾启用此标志，磁盘已有地图时仍可能复现黑屏。此功能用于按发布配置更新资源，不能保证 Unity 加载完成。

## 清单下载结束时留下什么

SystemIO.Start 在 0x6FF45C–0x6FF484 分别启动 resourceLoad 和 download。下载协程遍历 `m_DownLoadList`（+0x30），分包走 0x703DA0 提取，普通文件在 0x703E68 写盘。即使 `bAssetBundle` 为真，取得非空临时包后也会在 0x703EC8–0x703ED0 调用 `Unload(true)`。0x703F1C 记录时间戳。未见这两条下载路径生成带地图资源编号的 SLoadObj，或把对象放入 `m_ResourceList`（+0x28）。

清单类型 7（ASSET_BUNDLE_PACKAGE）在 0x6FFD34–0x6FFD38 进入分包分支。0x6FFF70–0x6FFF7C 写入 0x101，同时设置 `bAssetBundle`、`bPackage`。0x703D68 优先检查后者。提取函数在 0x701B84–0x701BCC 通过 FileStream 和 BinaryWriter 按分包内的偏移及长度逐项写盘，返回后在 0x703DC4 保存时间戳。此分支也无法提前注册地图对象。

## 地图何时可读

同版 SystemTask 的 m_questMapCnt（SystemTask.cs 第 431 行）不能通过服务器设置。OneTimeInitQuestMap 在 0x70600C 清零。首次调用要求旧 QuestMapWork 为 Unity 空对象（0x70BC20–0x70BC30），在 0x70BC74 保存对象后才于 0x70BC94 排队。0x70BC9C–0x70BCBC 虽然将计数与 4 比较，但恢复状态 1 在 0x70BBD4 直接跳到 0x70BCC8，不会再执行这段计数。正常路径先让出一次，队列检查为真时再让出一次，随后读取对象。不能按五帧等待估算。

SystemTask_methods.txt 第 133 行将目标帧率设为 60。SystemIO 的 resourceLoad 在 0x702730–0x70274C 计算单批时间预算 0.5 / targetFrameRate，约 8.33 毫秒。0x702F48–0x702F60 在对象间检查预算，超出时于 0x70305C–0x703068 挂起。该值限制同批加载工作量，不能据此推导地图超时时间。正式服核验时 50 张图均通过解析和地形校验，公网首图 GET 与工作区原包逐字节一致。静态检查无法证明客户端每次都能按时取得内存对象。

1. 0x738198 生成 `0x08000000 | map_id`，首图为 0x08000001。0x707078 固定返回 true，因此地图请求的 EResourceDataType 为 BUNDLE（1）。0x7381B4 转入 RequestLoad。0x6FF7DC、0x6FF834 分别比较加载队列与内存表中的 `uiId`，同编号已排队或已加载时不重复排队。0x6FF8EC–0x6FF964 按磁盘文件是否存在选择缓存路径或网络地址，随后写入 `m_QueueList`（+0x18）。
2. resourceLoad 在 0x702AE0 检查 WWW 完成状态，未完成时在 0x70316C 挂起。建包分支可再于 0x7031AC 发起 LoadFromMemoryAsync，在 0x702790 检查完成，未完成时在 0x7028B8 挂起。成功时取 mainAsset（0x7027F8 或 0x703204），没有贴图目标的地图才经 0x702D10–0x702D54 写入内存表。0x700380–0x70045C 的 GetObj 只在此表按同一编号找对象，未命中返回空。
3. 建图协程在 0x70BD20 调用 RequestExist。0x6FAD08–0x6FAD20 只检查加载队列是否非空或错误位是否置位，未检查具体地图。即使返回真，恢复状态 2 的跳转（0x70BBC4–0x70BBCC）也直接去 0x70BD3C，随后取对象。0x70BDA0–0x70BE10 检查对象、TextAsset 类型和字节数组。宽高来自第 1–4 字节（从 0 起算），地形从第 5 字节开始。只有填完网格才会在 0x70BF70 写入静态初始化完成标志。

**结论**　预下载能省去后续网络传输，但原包仍需从文件加载对象。加载协程可以多次挂起，建图协程只检查一次队列。在已核对的调用中没有找到通过清单、首页或助战回包把指定地图提前加入内存表的路径。静态核对无法判定具体设备的完成帧，也没有排除未解析的动态调用。首进现象和操作记录见[冷启动限制](QUEST_V63000.md#安卓冷启动限制)。

## 服务端验收

[签名入口测试](../tests/test_quest_contract.py)检查更新标志、地图类别、字节数、版本与初始化回包。[资源目录测试](../tests/test_resource_catalog.py)核对文件内容变更后 GET 返回 503 时，入口也会拒绝对应地图和立绘。[地图测试](../tests/test_quest_map_assets.py)在临时目录生成主资源指针为空但仍有 TextAsset 的包，验证服务端不会错误地接受它。项目现有 50 张地图主资源均可解析。

## 其他入口与战斗恢复

另外核对了[玩家整理的探索能力](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)、Android 6.3.0 的公告跳转、特殊活动、战斗恢复和协程入口。攻略未提供预加载参数。以下仅描述已核对的客户端分支。

- 公告及觉醒页 WebView 收到 `/quest` 时，在 0x67CFA4 和 0x6589D4 设置 MOVE_QUEST（18）。这两个分支只选择菜单，没有传入地图编号。
- MyPageQuestStart 在出战时把 QuestParam.map_id 存入 GlobalWork+0x27C。BattleSaveData.CQuest.reflection 在 0x6F8DDC–0x6F8DE0 读回这个字段，不会填充静态网格。MyPageQuestInit.update 在 0x60E9B4–0x60EA40 按战斗返回标记和开放状态处理淡入淡出和下一个菜单，随后两条分支都在 0x60EA58 从 QuestInitParam 取地图号。战斗返回标记由客户端设置，不能用首页的 quest_id 替代。
- 0x706030 以字符串启动 OneTimeInitMap，已定位的字符串引用为 0x705FDC 和 0x705FFC。原包中没有找到另一处使用地图迭代器、提前创建同一网格的委托入口。未恢复的动态调用仍有不确定性。

## 其他资源请求的编号

核对同一版本 SystemIO.RequestLoad 的五个重载（0x6FF5DC、0x6FFB28、0x6FFB40、0x6FFB4C 和 0x6FF66C）。按原包 EResourceID 和调用点检查是否有其他正常回包能在建图前同时选中地图路径、资源编号和 TextAsset 类型。

- 启动图、登录背景分别在 0x70D31C 和 0x5B2AF4 使用 0x480000。0x70F4F4 的标题数据使用 0x2000000 和 BINARY。剧情在 0x652C2C、0x6531D4、0x653248 走事件文件路径。
- 战国和箱召唤的 pictureName 影响 UI/img_gacha 下的路径。资源编号在 0x570CC0 和 0x576BF4 固定为 0x1001 和 0x2001。头像、立绘由模型号派生图像路径，均未发现请求 QuestMap 的通路。单独改变资源名无法同时得到 0x08000000 | map_id 对应的地图对象。
- 助战列表另有贴图加载路径。MyPageQuestHelper.loadStart 在 0x60E4B4–0x60E4EC 遍历 drawList，每项执行 StockChara.getModelId 和 AddSCharaTexCache。0x60E7AC 调用 IsLoadEndCharaTexCache。小头像缺失会影响助战阶段，不能据此认定选完助战后的静态网格故障已解决。

[签名回归](../tests/test_quest_contract.py)覆盖外观改变时大立绘可用而小头像缺失的情形。共享助战列表只列出当前头像可下载的候选，好友关系不变。无候选沿用原单人行，单人头像也无法提供时明确拒绝。当前资源目录实查 7547 个大立绘编号都有对应头像，文件配对不代表所有发布环境均可下载。

## 首次取图失败后为什么一直等待

6.3.0 ARM64 的加载协程在 0x70BD40 把状态设为 -1，0x70BD9C 调用 GetObj。返回空时，0x70BDA0 跳到 0x70BF8C 抛空引用，跳过 0x70BF70 的完成标记。MyPageQuestTop.isLoad 在 0x618944–0x618950 仍在等 QuestMapWork+0x28。此后即使资源到齐，这次协程也不会重试。[历史时序与绕行步骤](QUEST_V63000.md#L75)记录了首次取图和预下载后的实测差值。

再次点击入口时，0x70BC10–0x70BC30 对 GlobalWork+0x290 调用 UnityEngine.Object.op_Equality，0xDBA418 及 0xDBA494–0xDBA4E8 还检查 m_CachedPtr（+0x10）。0x70BC40–0x70BC74 直接创建 QuestMapWork，构造链 0x60C834 → 0xDBA0BC → 0xDB20DC → 0xDB58E0 → 0xDBB044 → 0xC0FEF8 未见原生对象绑定。这可以解释为何已有托管引用时仍能重新初始化并使用缓存。该指针值没有运行时实测。尚未找到能让原包在首次取图前等待就绪的回包字段。
