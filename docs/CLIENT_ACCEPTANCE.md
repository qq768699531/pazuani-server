# Android 6.3.0 试玩与接口验收

## 安装与游玩

使用个人试玩包 `Pazuani-6.3.0-personal-map.apk`，从同签名旧个人版直接覆盖安装。账号绑定本次安装，卸载或清数据可能无法找回。该包使用已授权的登录桥接、[本服 HTTPS 地址](CLIENT_WEBVIEWS.md)和一处[建图等待修复](QUEST_V63000.md)。未改变抽取、战斗、收据、错误分支或证书校验。

| 在哪里操作 | 可核对的结果 |
| --- | --- |
| 初选武将、教学、下载、公告、本阵 | 教学清单 43 个文件。常规清单从 2779 个文件、143627347 字节缩至 74 个文件、17217263 字节，其他立绘按需加载。见[资源记录](SERVER.md)。 |
| 本阵「メニュー」→「チュートリアル」 | 重玩可另选搭档，四波结束后回到原本阵。没有第二份首通奖励。见[弁丸存档重选五右衛門](FIRST_PLAY.md)。 |
| 「合戦」及「イベント」 | [普通合战和物语](BATTLE_LIVE.md)、[武将养成](GROWTH_LIVE.md)、[加护与宝珠](GRACE_LIVE.md)、[钥匙战、强敌与生存](CHALLENGE_BATTLES.md)、[觉醒和双六](BOARD_EVENTS.md)按各自解锁条件进入。专题记录列出实测关卡和采用的项目规则。 |
| 「妖魔討伐戦」 | 本人用符召唤，好友协战不耗符。每战个人両和经验即时结算，首次击败时统一发活动奖励。见[双端复验](RAID_COOP.md)。 |
| 「クエスト」 | 直接选择助战进地图，依次取钥匙、打守卫、开门、取钱。普通遇敌败退回起点满血，守卫败退保留落脚格、入战前血量和守卫伤害。见[撤退与续战](QUEST_V63000.md#退出战斗与重登续战)。 |
| 「ガチャ」与战后招募 | [本期卡池](SHOP_LIVE.md)只用强敌幻玉，普通幻玉保留。稀有十连前十张无★5时，第十一张保底★5。阶梯三步依次额外获得铜、银、金钥匙各一把。 |
| 「ショップ」→「戦国招福袋販売所」 | 每个账号每周可领一次士气回复药、斗志全回复药和银钥匙各一个，UTC 周四零时更新。原包有些按钮仍标价，本服订单不收费。主动用券、友情点或材料仍扣相应资源。 |

## 2026-12-30 的覆盖范围

[接口索引](V63000_ROUTES.md)中共有 189 条路径，开放 2 条 GET 和 185 条签名 POST。选定的客户端日志中，163 条开放路径至少出现过一次 HTTP 200。下列 24 条有服务端协议测试，缺少同样的客户端观察记录。两条关闭路径另列。这里统计的是曾到达的接口，不能据此认定每个玩法、每个异常分支或所有关卡均已通关。

| 原包路径，省略 `/~app03/v63000/` | 条件、实际线路与核对依据 |
| --- | --- |
| `request_savedata_check.php`、`request_stock.php` | 有档、无档查询和库存的[签名测试](../tests/test_simulated_routes.py)。本次新建和重登可观察到单独的建档、主页、编队及武将库存请求。 |
| `request_CharaParameter.php`、`request_syn_cam.php` | [武将参数、合成活动只读测试](../tests/test_secondary_live.py)。Android 武将页用 `mypage_chara_stockchara` 合并读取库存和合成活动。 |
| `request_chara_description.php` | 只有状态声明存在正文且确有已核实的内容时才显示。测试覆盖有、无正文两种情况。没有将测试传记写入正式资料。 |
| `request_adv_part_present_item_user_add.php` | [78 份剧情 XML](STORY_V63000.md)未检出 PRESENT 节点。[配置了进化素材的隔离测试](../tests/test_story_live.py)覆盖上限和重复领取。 |
| `request_explorer_event_start.php` | [活动登记测试](../tests/test_board_events.py)校验区域。实测探索进图走 `quest_init` 和 `quest`，遭遇需要真实移动。 |
| `request_survival_stage.php`、`request_survival_reward.php` | 关卡与奖励已经从 `survival` 一并返回。[挑战测试](../tests/test_challenge_live.py)核对独立查询与列表一致。 |
| `request_boss_get_persuasion.php` | 招募道具须绑定通关目标和有效次数。本期战后实测走[总大将抽取](SHOP_LIVE.md#捕获)。 |
| `request_gacha_param.php`、`request_get_select_stepup_gacha.php`、`request_box_gacha_reset.php` | 实测页签走 `gacha_param2`，本期一个阶梯组，ID 32 开强敌幻玉。多组选择和箱抽重置用[独立配置测试](../tests/test_shop_live.py)，不改当期池。 |
| `request_costume_change.php` | 容姿変更券分支见[外观测试](../tests/test_secondary_live.py)。缺少已确认的发券来源。实测改用本服免费订单并可解除。 |
| `apply_bill_item_unity.php`、`request_costume_change_bill_unity.php` | Android 记录为普通确认分支。Unity 别名和普通确认共享[同一笔收据](../tests/test_shop_live.py)。 |
| `request_mission.php`、`request_mission_cancel_sheet.php`、`request_mission_element_data_update.php`、`request_mission_userdata_update.php` | [任务页](SECONDARY_LIVE.md)被原包在 0x59E8A8 隐藏，msn 只改角标。战后统计可到达，盖章、换页和奖励为协议测试。 |
| `request_invite_code.php`、`request_invitecode_check.php`、`request_moba_req.php` | 原包 FirstPlayDirector 的初始分支在 0x789518 或 0x789644 跳到 0x789AEC，直接进入选将状态 16，跳过邀请输入。仅测试了本服身份、邀请码和去重记录，未发送外部邀请。 |
| `request_tutorial_progress_update.php` | [新教学](FIRST_PLAY.md)的首次、重播和进度查询均已观察。旧编队检查点只接受 FORMATION_1，不能直接写入完成进度。 |

`request_stock_add.php` 仅用于旧教程的武将 381 发放，当前流程无可核实入口。`request_debug_cache_delete.php` 是调试入口。两条关闭并按签名错误验证，不发卡、不清缓存。

## 增量复核

在仓库根目录将 `PYTHONPATH` 设为 `src;.`，运行[日志统计工具](../tools/audit_client_routes.py)。有新操作记录时只需加入新日志，不必重走旧流程。以下是本次使用的项目专用模拟器日志范围。目录与原始请求不提交。

```powershell
python tools/audit_client_routes.py "artifacts/duo19/server*.log" "artifacts/demo17/serve*.log" "artifacts/demo18/serve*.log" "artifacts/play-avd-3883/serve*.log" "artifacts/grace-avd/serve*.log"
```

只统计接口表中的方法、路径和对应处理器。HTTP 200 也可能带[签名业务错误](V63000_RESPONSE_IDS.md)。历史日志没有共享请求号，HTTP 状态和业务码分开统计，不能直接相减。重试、受控失败和修复前的记录保留在统计中。实际结论以对应版本的界面、请求顺序和持久化结果为准。
