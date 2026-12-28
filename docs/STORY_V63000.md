# v63000 剧情定义与核验

运行时从 MySQL 的 `story_schedule`、`story_actors` 和 `story_edits` 读取[已发布排期、角色与编辑](../src/database/story_store.py)。下文的 UTF-8 文件 `story_v63000.json` 描述导入格式。文件包含两个必填数组，`parts` 保存关卡与事件的关联，`characters` 保存剧情角色查询的对照数据。新库采用项目指定的顺序解锁规则。教程映射沿用定义库的 `tutorial_stories`。

## 003 剧情事件查询

用户确认开放 `request_adv_part_data.php` 的教程与已解锁普通剧情查询。007、014–017 已通过签名入口接入。查询不写回执，不能靠反复查询解锁下一话。

v63000 ARM64 中 INetReqAdvPartData.req 在 0x6C0188 和 0x6C01A8 写入两个整数，callback 在 0x6C028C 保存响应。选关用关卡剧情号和区域号，播放复查用实际剧情号和 -1。实际剧情只返回明确配置且满足解锁条件的映射。原版检查 m_selectBattleAdvEventFlag（0x5BAB58、0x5B87F4），跳过播放不能证明四项事件号均为零。旧提交 c33704b 的演习场响应没有事件来源，已删除。默认排期没有 (0, 1)，该请求返回 404。显式配置的同键关卡仍按排期和前置回执核验。

[普通合战](BATTLE_LIVE.md#普通关配置)另有一种明确无事件的查询。MyPageBattle 在 0x5B8130–0x5B8148 等待战斗预览和 003 均完成，之后根据是否有开场事件决定播放或直接进入战斗。服务端先查已有剧情映射。只有未匹配映射、请求键为 `(0, 正数区域号)`、教程完成、该区域已解锁且排期显式写有 `no_story=true` 时，才返回 `advPartId=0`、当前 `area_id` 和四个零事件号。未知、未解锁或未声明无剧情的区域返回 404。此为项目推断，不产生剧情回执、待播项或赠礼资格。[新库测试](../tests/test_normal_campaign.py)核对随包区域 2001 以及被拒绝的区域。

对照原始 XML、TXT 和资源包，默认三种教程初选均使用 (1, -1)。事件 1 的 Tutorial001 以唤醒玩家、准备战斗开始，事件 2 的 Tutorial002 在战后自我介绍。TOP、START 对应 1，END、HOME 对应 2，槽位来自项目定义。普通剧情共 75 个脚本，全部与默认排期对应。900001 属于 Debug。没有把上述编号分配给演习场。

[玩家整理的学园人物表](https://privatter.net/p/3509382)记载鬼一法眼担任剑道部主将、桃太郎与辉夜姬在助太刀部的分工，与脚本 104、308 相符。[官方角色预告](https://x.com/racjin_pazani/status/885669089196228609)的项目存档也列出鬼一法眼村正。上述资料只印证人物与情节，未给出关卡到事件号的映射。普通剧情顺序沿用项目规则。

## 顺序解锁

教程完成后开放 101。普通脚本按事件号升序排列，每个事件独立使用相同的关卡号、区域号和剧情号。仅 START 播放回执完成该条，已读可重播。跳过未收录编号，例如 105 后接 201。1002 与 1003 两种走向依次开放。该顺序由项目指定，未声称是原服排期。默认物语不向首页推送。显式提供的 `story_v63000.json` 仍独立控制其排期。

## 播放后的战斗

v63000 播放 START 后仍会调用 `MoveBattle`。默认顺序物语采用项目规则，每话提供一场单敌、1 点生命的普通战。预览与战斗序列使用同一敌人，战斗不消耗士气或斗志，不发放经验、钱或掉落。战斗胜负不影响播放回执和下一话解锁。显式排期不自动套用这套规则。

每位玩家保留一场独立的物语战。同一区域重试复用返回键和棋盘，新区域请求序列时替换旧场次。`request_useStamina.php` 接受 -1 或 0。结算按 `btlclr_json.area_id` 核对当前场次，不依赖 `cam_mode`。结算后返回键失效。物语战任务上报只关联最近的结算，再次取序列后不接受上一场上报，详见[战斗结算](BATTLE_LIVE.md)。未生成序列或区域错误时拒绝结算。

6.3.0 的 MyPageResult 第 1055、3388 行依次发起战果和任务请求。INetReqBattleClr.req 将只含 `area_id` 的对象写成 JSON 字符串，另发两项模式标记、双六编号、任务数和奖牌倍率。callback 读取 BattleClrResponse。网络出错后，DirectorBase 第 817–821 行调用 NetworkManager.retryNetRequest，第 236 行重新发起原请求。问卷 D09 仅说明掉线后对话从头开始，[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)也未提供结算重试规则。

本项目把物语战原包六项参数及真实应答随当场任务凭据保存。[签名回归](../tests/test_story_stages.py)核对同场重复请求只读取第一次的应答，既不重新开放续战，也不覆盖已提交的任务计数。改动参数或替换凭据后不再命中该回执。客户端未在结算中提交返回键，若已重开同一区域且新旧请求完全相同，无法从协议区分所属场次。

两名好友同时读取助战列表再进入同一话时，临时 MySQL 曾出现一方预览无响应。物语战预览要写入敌将，随后取序列必须与预览一致。服务端将预览、取序列和结算分别放入已有的单进程战斗写入队列，事务结束即释放。播放对话、确认零消耗士气、实际游玩期间均不占用队列。双账号签名测试核对各自预览、独立返回键及结算后的士气。

## 数据来源与边界

客户端 `MyPageBattle.Update` 在 0x5B80E4 读取选中关卡的 `adv_part_id`，在 0x5B80FC 读取区域的 `area_id`。`request_adv_part_data.php` 的响应提供实际播放的 `advPartId`。客户端在 0x5BAB70 检查开场条件，在 0x5B8810 检查战后事件。随后 `EventPlayTask` 可用返回的 `advPartId` 和默认区域 -1 再次查询。

资源 XML 的 `MessageFile` 可以证实脚本引用。脚本目录、资源名和编号顺序都不能确定原服关卡、事件配对及开放条件。录入时应逐项保留原始响应，并用已确认的服务器配置或对应请求记录补充条件。缺少依据时应留空整个条目，避免用猜测补齐字段。请勿把会话、签名、设备信息或其他玩家标识放入定义。

## 客户端触发和事件编号

`MyPageBattleTypeTask.Type.ADV_EVENT` 为 2。`MyPageBattle.CreateINetReqMyPageStage` 在 0x5B9374 至 0x5B938C 同时置 `cam_mode` 和 `adv_event_mode` 为真。进入区域后，0x5BAB58 至 0x5BAB84 同时检查物语战标记、正数 `advPartId` 和正数 `start_event_id`。战后入口另检查 `end_event_id`，0x5B8830 缓存的是 `advPartId`。首页从待播列表启动 HOME（0x5A0448），其他活动可触发 TOP。在该入口，`MyPageBattle.Update` 的流程如下。

1. 选区请求使用 `stage_id`，预览使用 `area_id`。0x5B8EE0 和 0x5B8070 将非普通战的 `cam_mode` 置为真。两个请求均不再传 `adv_event_mode`。
2. 0x5B8130 至 0x5B8148 等待战斗预览与剧情查询同时完成。无开场时 0x5B883C 跳往 0x5B8CBC。有开场时 0x5B84AC 检查 `EventPlayTask.IsEnd`，0x5B84CC 跳往 0x5B8CC4。两条路径均在 0x5B8CC8 调用 `MoveBattle`。没有发现物语战在开场播放后直接结束关卡的分支。
3. 0x653094 至 0x6530B8、0x653288 再次按 START 和正数 `end_event_id` 设置战后剧情号。`MyPageDirector` 在 0x5C9798 至 0x5C97B4 读取这一编号并用 END 启动播放。

武将获取提示查询可见于 `MyPageArmyTop.CharaGetEnd`（0x546C48）、`MyPageCharaAwake.checkAdvPartOpenInit`（0x54C64C）、`MyPageGachaTask`（0x58507C 和 0x585BAC）、`MyPageBossGet`（0x5BE304 和 0x5BE3B0）。这些调用只提供武将列表，客户端回包类型仅有 `isAdvPartGet`、`stageNameList` 和 `charaNameList`。没有提供由角色号反推出关卡号、区域号或后续事件编号的换算规则。

`EventPlayTask.Update` 在 0x652A4C 至 0x652A5C 以区域 -1 查询实际剧情号，在 0x652EF4 至 0x652F1C、0x65359C 至 0x6535D4 按触发类型取对应事件号。下面三个接口的 `event_type` 含义不同。

| 接口 | 客户端传值和证据 |
| --- | --- |
| `request_adv_part_present_item_list.php` | 预加载礼物。0x652EB4 读取 `m_advPartId` 和 `m_eventId`，0x652ED4 构造请求。已开放的有效脚本没有礼物时返回空列表。 |
| `request_adv_part_present_item_user_add.php` | 领取礼物。0x6554B4 把同一对编号交给 `EventElementPresent`，0x77FF48 至 0x77FF70 构造请求，0x6C09DC 取事件号写入。礼物目录按实际剧情号、事件号和礼物 ID 匹配。 |
| `request_set_adv_part_play_flag.php` | 播放回执。0x652A74 至 0x652A98 读取 `m_advPartId`、`m_eventKind`。回执只使用 0 至 3 的触发类型，领取礼物不会产生播放记录。 |

## 014–017 武将提示、赠礼与播放回执

联网复核了[学园与城市的玩家整理](https://privatter.net/p/3509382)及[2021 年玩家介绍](https://kemodrive.com/pazani-introduction)。前者记录人物和所属社团，后者展示合战与活动获取武将。未找到证明武将和剧情对应关系、首页排期、赠礼内容或超限处理的原服记录。以下采用已有项目排期和库存规则。

- 014 为获得武将后的剧情提示。按 `INetReqAdvPartCharaGet.req` 和回调的字段读取，匹配条件见下文 `acquired_chara_ids`。对白所用的角色、名称与模型由独立的 `request_chara_name_model_id_list.php` 提供。
- 在 Android 6.3.0 的 `dump.cs` 第 24859、24883 行，PRESENT 对应 Element 类型 10、KeyFrame 类型 14。[脚本索引](evidence/EVENT_SCRIPTS.md)所列 78 份 XML 均无这两种节点。新库的 `story_gift_definitions` 为空，因此实际已解锁脚本的 015 预加载返回空数组。未证实原服是否另有赠礼脚本。
- 016 只处理服务端明确配置的进化素材。按 `INetReqAdvPartPresentItemUserAdd.req` 第 27–46 行解析字符串 `presentParam`，只取其中的礼物编号。015 和 016 都先核对普通剧情解锁或本存档初选对应的教程脚本。单独配置礼物不能解锁脚本。客户端 `EventElementPresent` 第 274–327 行读取当前余额和持有数，两个接口都从存档读取。
- 推断规则沿用现有礼包的每种素材容量及扩容值。整份超限时拒绝，保留未领状态。素材入库和领取凭据在同一事务中提交，重试不增发。领取不代替 017，只有对应触发类型的有效播放回执生效。[签名测试](../tests/test_story_live.py)覆盖重试、超限、他人初选、未解锁脚本和跨账号隔离。

## 007 首页待播剧情

按用户决定，与 017 播放回执及播放依赖一起开放。默认排期没有推送，显式排期可按下列规则配置。

### Android v63000 首页流程

- `INetReqAdvPartAllUserStockHome_methods.txt` 第 9–46 行显示回调号为 71，`request_adv_part_all_user_stock_home.php` 只使用通用会话、用户和设备参数，解析为 `AdvPartAllUserStockHomeResponse`。同目录 `MyPageHomeMenuTop_methods.txt` 第 1749–1752、1799–1815、1920–1952 行显示主页等待请求结束，再读取整数列表 `advPartIdList`。空列表跳过首页剧情。
- ARM64 `libil2cpp.so` 0x5A03D4–0x5A0448 检查数量至少为 1，取索引 0 的实际剧情号，以类型 3（HOME）创建 `EventPlayTask`。0x5A0480–0x5A0488 调用 0x8C1544 移除索引 0，列表长度减一并前移后续元素。这只改变本次响应的内存列表，不能据此写入玩家播放记录。
- 播放任务以实际剧情号和区域 -1 复查 003，按 HOME 取 `home_event_id`。015 用此脚本号预加载赠礼。017 提交实际剧情号和触发类型 3，详见上文 `EventPlayTask.Update` 的地址和参数。收到 HOME 回执前，刷新首页仍能取到该剧情。

### 现有项目筛选规则

[首页查询](../src/game/signed_player_routes.py)检查存档，按[剧情排期](../src/game/story_progress.py)顺序读取普通剧情。教程完成且满足全部 `requires` 后，仅列出 `home_stock=true`、`home_event_id>0` 且该存档没有对应 HOME 回执的 `response.advPartId`。其他类型回执不能消耗首页待播项。查询不写入进度。默认顺序物语全部关闭推送，教程映射中的 HOME 事件也不会自动入队。以上筛选和顺序沿用项目配置，原服排期未知。

## parts 数组

每条记录对应一次关卡与区域的剧情查询。关卡可包含多个区域，按配置顺序展示。所有编号均为整数。

| 字段 | 来源与含义 |
| --- | --- |
| `stage_info` | `request_mypage_stage.php` 的单条 `StageInfo`，保留原始字段，包括正数 `stage_id`、`stage_name` 和可为 0 的 `adv_part_id`。 |
| `area_info` | `request_mypage_area.php` 的单条 `AreaInfo`，包含正数 `area_id`、`area_name`、`area_consumption`、`num_battle`。 |
| `response` | `AdvPartDataResponse` 的六个整数字段，分别为 `advPartId`、`area_id`、`top_event_id`、`start_event_id`、`end_event_id`、`home_event_id`。区域须与 `area_info` 一致。 |
| `requires` | 显式前置回执数组。教程完成后，满足所有前置回执才能查询。空数组表示没有额外前置回执。 |
| `completion` | 显式完成回执数组。非空且全部满足时，区域显示已完成。空数组不会自动标记完成。 |
| `home_stock` | 布尔值。为真时须有正数 `home_event_id`，解锁后进入首页待播列表，直到收到该剧情的 HOME 回执。 |
| `acquired_chara_ids` | 可选。明确关联该关卡的武将 ID 数组。缺失时不产生武将获取提示。 |
| `area_param` | 可选。仅用于开场预览，保留对应的原始区域数据。剧情定义不提供战斗扣费或结算规则。 |

每条回执使用 `[advPartId, event_type]`。客户端事件类型 0、1、2、3 分别对应 TOP、START、END、HOME。正数 `response.advPartId` 及查询键 `(stage_info.adv_part_id, area_info.area_id)` 各自唯一。查询键与回执编号可以不同。已播放记录按存档隔离，查询不生成回执。

`request_adv_part_chara_get.php` 使用客户端传入的 `chara_id_list`。0x6C0530 和 0x6C0540 分别调用 `ToJson` 与 `Write(string)`。服务按请求顺序匹配当前持有且明确关联可用关卡的武将，按武将与关卡去重，成对返回 `stageNameList` 和 `charaNameList`。无匹配时 `isAdvPartGet` 为假，两个数组均为空。不会把关卡奖励 `get_item_id`、剧情角色号或模型号当作武将关联。

## 剧情角色

[脚本索引](evidence/EVENT_SCRIPTS.md)覆盖 75 个普通脚本。192 个普通出演角色由 `tools/build_story_actors.py` 根据文本主键生成，另有 [8 个场景专用映射](STORY_ACTOR_ART.md)。这两部分独立于关卡配置，实录对照可以覆盖同号角色。仅有出演记录不产生武将获取条件。

`EventPlayTask` 在 0x654014 只排除 -1，0x652E78 起单独请求窗口名称。NAME 为 0 和 1 的帧均带 NAME_STRING。0 没有出演角色，响应保留空名称和零值以对齐三个数组，显示文字取同帧脚本。1 仍按武将资料查询。审计会检查同帧名称。

## characters 数组

每条记录把 `request_chara_name_model_id_list.php` 的请求字段 `chara_id_list` 和同次响应的 `nameList`、`modelIdList`、`rarityList` 放在同一个对象内。请求列表允许 JSON 字符串或整数数组，四列须等长并按原顺序一一对应。模型取客户端原始索引，服务在内部转换资源编号，返回时再转换一次。剧情角色配置只应用于该查询接口，不写入图鉴或库存。对同一剧情角色的冲突定义会被拒绝。

## 资源审计

在仓库根目录运行以下 PowerShell 命令。

```powershell
$env:PYTHONPATH="src;."
python tools/audit_story.py "../pazuani-decompile/Pazuani-6.3.0/evidence/unity-recovery/unity-export/ExportedProject/Assets/Resources/event"
```

审计读取导出 XML、TXT、运行资源包与配置，不写数据库。可用 `--runtime` 指定其他运行目录。报告把教程和调试脚本单列。若存在缺失资源、未分配脚本、配置中未知的事件或缺少剧情角色对照，工具返回非零退出码。角色统计涵盖画面和对话窗口中除 -1 外的引用。资源齐全仍需核实原服剧情配置和客户端实际播放。

## 物语脚本编辑

后台「剧情图鉴」对已有普通事件开放「剧情对白」和「演出时间轴」。这是待核实编辑功能。对白按帧排序，每帧一条，可编辑说话人、显示名、窗口类型和多行台词。上移下移交换两条对白的时间位置。插入位置已占用时顺延后续对白和演出，删除对白保留时间间隔。取消可放弃本次所有未保存修改。

演出按 Element 分轨。可添加或删除角色、背景、音乐、音效、等待、特效和淡化轨道。唯一的对白窗口保留。位置和缩放填写 (x, y)，透明度为 0 到 1。背景切换可在同一帧添加背景 ID 和背景名称。编号采用剧情资源自身的值。新增轨道默认值、动画编号、循环、隐藏部件、旋转和颜色等缺少原版实例的参数按项目规则处理，需在实际客户端验证。

脚本保存时重建有效对白索引并同步校验 XML 和 TXT 两个资源包。未引用的旧文本和越界对白不进入新脚本。修改与其他剧情设置一同写入定义库旁的 story_edits.json，下载时动态生成资源，不覆盖原包。已有客户端缓存、另行加载的 bin 资源和实际播放效果需单独核验。
