# Android 6.3.0 的 24 条接口触发条件

2026-12-30，接续 [客户端验收记录](CLIENT_ACCEPTANCE.md)。这 24 条来自上次日志中没有 HTTP 200 的开放路径。本次从游戏内触发 4 条，另 20 条保留协议验收结论。未修改客户端逻辑、入口可见性或剧情脚本。表内省略路径前缀 `/~app03/v63000/`。

## 模拟器实测的 4 条

项目专用 PazuA，Android 客户端 6.30，versionCode 6301，使用已有登录桥接、本机地址和建图等待修复。两次独立的临时 MySQL 8 校验都按同一份 7547 条武将身份快照回读，身份与模型差异为 0。核对过可玩名单无占位名。武将说明、变更券、箱抽和限定友情仅用隔离数据，不向正式服导入。

| 接口 | 原包的触发条件和请求顺序 | 实测结果 |
| --- | --- | --- |
| `request_chara_description.php` | 武将编成中长按已知的队长。`MyPageCharaStatusDetailTask` 在 0x668ED0–0x668EE0 判断说明标志和未知状态。点「武将説明」才传 `em_id=5379`，无需另发 `request_chara_status`。 | A103bookbtn、A103description。显示武将名和标记为测试的正文，未增减库存。缺正文时各入口都不展示说明按钮。 |
| `request_costume_change.php` | 「容姿変更」先查 `request_chara_costume_list`，选择与默认、当前外观均不同的模型。有券确认时走 0x6602CC，传 `em_id=5379`、`serial_no=0`、`costume_change_id=305378`。 | A103ticket、A103changed、A103zero。余额 1 → 0，实例模型 305379，重新进入仍生效。免费解除后恢复默认，库存始终 4 人。[无券的订单路径](SECONDARY_LIVE.md#觉醒和更改外观)单独验证。 |
| `request_get_select_stepup_gacha.php` | `request_gacha_param2` 给出可选阶梯。点「セレクト」打开 `select_stepup_gacha_page.php`，关闭网页才由 0x592518 构造请求。无需传组号，即使只有一组也会请求。 | A103select、A103selected 返回组 1，未抽取。另在打开面板后撤下隔离库的金钥匙，A104closed 正常显示未开放，返回组 0。0x58EF0C–0x58EF14 对相同组及 0 都不切换。回本阵重进后 A104refresh 显示阶梯停办，A104normal 仍显示强敌幻玉。 |
| `request_box_gacha_reset.php` | `boxMode=0` 且 `boxReset=1`。点「まわす」先发 `request_campaign_gacha(gacha_id=32)`，展示结果后再查参数。点「補充する」并确认，0x58EF90 发重置请求，`vc` 为字符串 `"63000"`。 | A103normal、A103boxcard、A103resetask、A103reset。余量 3 → 2 → 3，重置回包 `numRemain_=3`，持有数 4 → 5 → 5。A103period 验证再进入时没有 2020 年示例日期。[当期仍为强敌幻玉](SHOP_LIVE.md)。 |

日志为 `server103d.log`、`server104d.log`，请求、回包和库存读数分别核对。日志内的模型号按服务端投影前后的含义区分。隔离服验证了有券分支，原服发券来源、完整传记和当期箱抽名单仍未确认。

**阶梯由开放变为关闭时的限制。** A104refresh 显示停办，切到普通抽取成功，但 05:56:22.941–05:56:38.575 UTC 进程 4055 报了 939 次 `CStepUpPanel.Update` 空引用。切页后停止。保持同一隔离存档和闭池响应，冷启动进程 4383 的 A104coldpanel 显示相同停办页，Unity 错误为 0。不能仅看截图将同进程的切换记为无异常。

`CMyPageGachaPageTicket.unload` 在 0x57F330 销毁对象、0x57F4C8 清 `m_TopObj`，未清 `m_aPanel`。再进入时，`reflectionData` 在 0x57F888 遇到 `stepup=null` 直接跳到 0x57FA94，跳过了 0x57F9D4 的面板数组赋值。`CMyPageGachaPageBase.update` 在 0x56E7AC–0x56E7F4 继续遍历旧数组。空数组也不可用，非 null 时 0x57F9F8 直接读第 0 个元素。现有协议没有清除上次面板引用的字段，服务端关闭时仍按原包分支返回 null，不下发虚构的抽取组。

补查其他回包字段。`MyPageGachaTop` 在 0x58EF0C–0x58EF14 处理选组回包，0 或原组号结束详情，换成另一有效组时才刷新。`select_stepup` 在 0x57FA08 读取，此时已取过 `stepup[0]`。`CStepUpPanel.checkCampaign` 在 0x57D788 固定返回真。`start_date` 和 `end_date` 由已创建的面板读取。没有找到用这些字段重置旧数组的分支。`GachaParamResponse2.gachaPossible` 也未见用于清理旧面板。按用户要求保留原 APK 逻辑，缺少任何一档赠品时统一关闭该组的展示、订单和抽取，避免支付后无法发奖。开放中的其他组仍单独可用。

## 没有观察到原包调用的 20 条

定位依据为用户提供的 Android 6.3.0 ARM64 程序、`dump.cs`、方法和运行时字符串索引。定位请求写入后反查构造处、上层状态和界面，再对照实际日志。未找到直接调用表示本版本缺少已证实的触发链，不能排除其他版本或动态入口。

### 5 条仅查到地址常量

`NetworkManager` 声明了这些地址，当前运行时字符串索引中未检出对应路径。单独的常量、响应结构或回调编号不能证明会发出独立请求。

| 接口 | 本版本的实际流程与协议验收 |
| --- | --- |
| `apply_bill_item_unity.php` | `dump.cs` 第 70412 行。Android 走 `create_bill_item`、SDK、`apply_bill_item`（server89d）。[同一交易经两条确认路径](../tests/test_shop_live.py)只交付一次，取消后拒绝。 |
| `request_costume_change_bill_unity.php` | 第 70458 行。无券时实际用 `request_costume_change_bill_apply`（server91d）。复用同一订单，重发不能撤销后续的免费解除。 |
| `request_syn_cam.php` | 第 70428 行。`request_mypage_chara` 的 `MyPageCharaResponse.synCamData` 才包含合成活动。`request_mypage_chara_stockchara` 只更新 `stockCharaList`（第 73506–73525 行，server103d）。[曜日测试](../tests/test_weekday_battles.py)对照活动开启前后倍率。 |
| `request_survival_stage.php` | 第 70471 行。`request_survival` 已带各难度的 `stage_data`，开战走 `request_survival_event_start`（server65）。独立查询返回的 `em_stage_no` 与列表一致。 |
| `request_survival_reward.php` | 第 70472 行。同一列表含 `reward_data`，独立读取 `em_data` 不发奖。[逐关、全通与撤退](CHALLENGE_BATTLES.md)分别按结算请求处理。 |

### 8 条有请求代码，未找到实际调用方

前五条未找到对应请求对象的直接构造调用，后三条未找到对网络方法的直接调用。另查了方法名字符串和类型引用。

| 接口 | 构造或写入位置 | 实际路径与核对结果 |
| --- | --- | --- |
| `request_savedata_check.php` | `INetCheckSaveData` 0x6A5010，0x6A50B4 调用网络方法，0x6A513C 读取 `SavedataCheckResponse`。 | 原包标题和建档见 server85d、server104d。[建档与重登测试](../tests/test_game_http_journey.py)中无档为 0，有档为 1。 |
| `request_gacha_param.php` | `INetReqGachaParam` 0x6A1FD4，读取 `GachaParamResponse`。 | 实机走 `request_gacha_param2`。旧参数页核对友情点、券数和阶梯开放状态，查询不推进步数。 |
| `request_boss_get_persuasion.php` | `INetReqBossGetPersuasion` 0x6BB78C，写入 `itemNo`、`charId`、`charLv`。 | 实际走 `boss_get_gacha_param` 和 `boss_gacha`（server95d）。[说得测试](../tests/test_challenge_live.py)核对通关目标、等级、道具和尝试次数。 |
| `request_explorer_event_start.php` | `INetReqExplorerEventStart` 0x6CBED0，写入 `area_id`。 | 实机由 `quest_init`、`quest` 进图，移动后走 `quest_event_start`（server101d）。[单独登记](../tests/test_board_events.py)不产生遭遇或奖励。 |
| `request_moba_req.php` | `INetReqAddInviteMobatomoList` 0x6BC028。0x6BC1B8 把字符串转换成整数，0x6BC280 以 JSON 字符串写 `mobafriend`。 | [邀请测试](../tests/test_secondary_live.py)按日去重。未发送外部邀请，未直接增加好友或奖励。 |
| `request_stock.php` | `NetworkManager.RequestStockChara` 0x6CE748，回调号 21。 | 同名的 `MyPageCharaWork.RequestStockChara` 在 0x548B5C、0x548B78 实际创建武将页库存、持有数两个请求（server103d）。独立库存接口核对重登后的实例和序号。 |
| `request_CharaParameter.php` | `NetworkManager.RequestCahracterParam`（原拼写）0x6CE1F0，0x6CE27C 写 `em_id`，回调号 14。 | 编成和图鉴可直接取随库存及 `dukan` 下发的参数。换队长另有 `chara_status`（server98d）。独立查询校验身份和说明标志，不创建库存。 |
| `request_invite_code.php` | `NetworkManager.RequestInviteCode` 0x6CEB88 写字符串 `invite_code`，回调号 4。 | [原服帮助](https://www.racjin.co.jp/pazani/help/c.html)提过从公告查看邀请 ID，未确定本版该字段的实发值。本服只读取本人九位公开号，不据此绑定邀请人。 |

### 7 条有上层逻辑，当前入口或内容不满足条件

| 接口 | 触发条件与限制 |
| --- | --- |
| `request_invitecode_check.php` | `FirstPlayDirector` 在 0x7898F8 留有校验，但首次初始化的 0x789518 和 0x789644 都转到 0x789AEC 的选将状态 16。独立校验区分他人有效码、本人和无效码，不发奖。 |
| `request_tutorial_progress_update.php` | `MyPageBattle.Update` 旧箭头窗口完成后在 0x5B75C8–0x5B75D4 只发送 `progress=1`（FORMATION_1）。[新教程](FIRST_PLAY.md)走初选、首战、领奖，重播不补发。拒绝用该请求直接写 8 或 9。 |
| `request_adv_part_present_item_user_add.php` | `EventPlayTask.InitObject` 0x6554E4 创建 PRESENT 元素，0x77FF70 才构造领取请求。随包 [78 份脚本](STORY_V63000.md)没有对应节点。实机有预加载（server99d），[隔离测试](../tests/test_story_live.py)按 0x6C0998 序列化整份预加载对象，验证满仓、重试和伪造数量。 |
| `request_mission.php` | `MyPageHomeMission.Update` 0x598AD0 进入任务子页后构造。首页默认是子页 0，`home_menu_nin` 被 0x59E8A8 关闭，`msn` 只影响角标。实机战后仍发 `request_mission_update_battle_param`（server101d）。 |
| `request_mission_userdata_update.php` | 任务子页 0x598BE4 调用 `communcateDataUpdate`（原拼写），0x59AD58 先提交页状态和 8 条连线。旧页回写及伪造完成数被拒绝。 |
| `request_mission_element_data_update.php` | 接着在 0x59AE3C 逐格提交 8 个整数。新盖章发出时 clear=1、reward=0，确认后重读为 1、1，重发不重复计奖。 |
| `request_mission_cancel_sheet.php` | 0x59A704–0x59A724 区分全达成和过期，0x598B28 构造请求。本服当前表无期限，全达成后 mode=1 换表。[任务测试](../tests/test_secondary_live.py)核对页身份、邮件和旧页拒绝。 |

任务页登记在 0x5976EC，首页初始子页见 0x59771C，切入任务子页见 0x5A0994–0x5A09A0。已有[按钮禁用实测](SECONDARY_LIVE.md#任务表)，本轮没有重复改角标、模拟点击隐藏对象或补造剧情。
