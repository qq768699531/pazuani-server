# 6.3.0 首页、任务、武将操作与邀请

## 首页

MyPageResponse 和 MyPageCampaignResponse（dump.cs 第 71783 行起）、MyPageDirector 的活动入口和 MyPageCockpit.SetActiveBigbossDisp 决定活动编号和可见讨伐数。读取首页时在同一存档快照中取友情点、已发布卡池、活动资格和好友求援。首页和讨伐列表不会生成首领或开始计时。首格为未发现时，确认使用一张妖魔符才创建个人遭遇。响应丢失时再次用符返回尚存活的同一只妖魔，好友参战不耗符。教程中不展示这些活动，缺失探索地图时不报探索入口。详见[讨伐与挑战](CHALLENGE_BATTLES.md)和[棋盘活动](BOARD_EVENTS.md)。

### 总大将更换

原包 MyPageCharaFormation 在 0x5541EC 判断选中槽为 0，0x554264 发 `request_chara_status`，新卡详情页本身不一定请求这个接口。两台模拟器各自从编成页选择第一队总大将，点「入れ替え」，确认替换 5176 为 5。原包发 `chara_status(em_id=5)`，退出时发 `equip`，随后 `equip_data` 回读。A98changeteam、A98teamagain、B98capback 和 A98helpersmall 确认队长、首页和好友借将页一致，Lv1、HP 148、攻击 128、回复 127，见 server98d.log。

## 任务表

**6.3.0 的本阵入口限制。** `MyPageHomeMenuTop.setFrameIn` 在 0x59E874 取 `home_menu_nin`，0x59E8A8–0x59E8B4 无条件传 false 关闭该对象。UI_home.unity 中它和菜单按钮位于同一坐标。`INetHomeParam.getMissionDispNum` 从 msn 取数，0x59F154–0x59F234 只改变子对象 home_maru_wh 和 txt_menu_num。隔离服把 msn 设为 1 并确认实际回包，PazuB 的 B97home、B97mealhome 均只见菜单，未请求任务页。没有通过改客户端或替换菜单来开放。下列盖章、换页和领取是协议级验证，不能视作客户端全流程已通过。

- MyPageHomeMission.missionInit（0x598F68）、MyPageUIMission.setMissionData（0x59C00C）处理位置 0–8。dump.cs 第 74677–74728 行的 MissionUserData 和 MissionUserMissionElementData 对应页和单格。INetReqMissionUserDataUpdate 第 25 行起逐项发送八个 `em_mission_line_status_N`。INetReqMissionElementDataUpdate 第 37–69 行发送编号、进度、配额和领取状态。
- [任务实现](../src/game/missions.py)只接受服务端扣士气并结算的关卡记录。战后接口没有场次编号，按该存档最近的结算记录接收一次。相同上报重试不会重复计算，冲突数据拒绝。教程和剧情不会推进任务。格子确认必须匹配当前页，客户端不能通过回写达成数取得额外奖励。战斗过程仍由客户端运行，服务端无法独立核实连锁、击破与消珠次数。
- 客户端 `mypage_msg.txt` 第 777–791 行说明 1、3、5 列和全达成后通过邮件领取。暂定单张三乘三任务表，以三连锁、一次必杀、一次击破、六色各五颗为目标。最大连锁取最高值，其余累计至配额。按第一关 100 两为单位，四档各发 100、200、200、300 两。进度和邮件在同一事务中提交。全达成换表后更换任务编号，不能用旧确认更新新表。以上配额、金额、任务名及换表规则是项目推断。

### 盖章和连线确认

Android 6.3.0 在 0x59906C 将完成和奖励标志传给 setMissionData。已盖章的格子直接进入 CLEAR_LOOP（0x59C2E4–0x59C300）。MyPageHomeMission.Update 在 0x598BE4 调用 communcateDataUpdate，先遍历页，再遍历全部格子创建请求（0x59AD58、0x59AE20–0x59AE3C）。单格请求从原数据读取八个整数（0x6CAA18–0x6CAB68），不发送标题和说明。Update 在 0x598B40 检查通信状态，结束后才在 0x598B50 调用 communicateUpdateEnd，把面板完成状态写回奖励字段（0x59B4D8–0x59B4DC）。

因此首次完成的格子发出时 `em_mission_clear` 和 `em_mission_reward` 分别为 1 和 0。服务端按当前格子核对，确认后再读为 1 和 1。若同一份请求重发，旧的 0 不会清章，未盖章时也不接受预填的 1。确认不改变战斗进度或邮件奖励。

MyPageUIMission.checkMakeLine 在 0x5A34BC–0x5A34C8 区分新线 1 与已显示线 2，0x5A3660 把新线改为 2。0x5A3680–0x5A3690 统计两类线的条数。服务端只允许原值或 1 变为 2，按页记录已显示的线，重复确认不会再发邮件。MyPageHomeMission.updateIdle（0x59A704–0x59A724）以模式 1 处理全达成，模式 2 处理过期。当前表无期限，只在全部完成后以模式 1 换表，并清除旧页显示记录。

## 武将与外观

- INetReqUserStockCharaSettingUpdate 保存武将种类级别设置。`mypage_msg.txt` 第 907–912 行说明自动出售与自动觉醒互斥。MyPageCommonDarumaResult.Obj.SetChara 和 MyPageResult.add_chara_icon 读取 `auto_sell_awake_ret`。普通抽取和合战掉落仅处理刚发放的实例。按已有项目规则，自动出售按单卡售价入账，觉醒按实例序号选首个可用同款目标，免手续费，无目标保留新卡。设置不触发批量清库存。
- MyPageCharaCostumeChangeTask 第 230、239、544、889、929、987 行和 INetReqCharaCostumeList 确认模型列表及当前外观。仅有实际持有的实例可操作，模型列表限基础和已配对的外观，协议序号按客户端下标处理。解除恢复默认，有券直接变更，无券走本服免费订单。
- PazuA 的 A96detail 至 A96reread。在武将编成中长按队长 5176，先开自动出售，再开自动觉醒。两次分别请求 user_stock_chara_setting_update，第二项点亮会取消第一项。点星标后请求 update_favorites_user_stock，chara_list 为 JSON 字符串，含 uid、chara_id、serial_no、favorites，另传 isStorageRoom=false。退出再长按同一人，user_stock_chara_setting_get 后星标和自动觉醒都保留。本阵菜单的武将图鉴点持有的 142 和历史发现的 22 均直接使用 dukan 的参数及设置查询，未发 chara_status。
- [加护与宝珠](GRACE_LIVE.md)支持战后候选装备、保留原效果、排序和替换。加护宝珠合成按实际选择消耗一只或两只附有宝珠的狐狸，校验实例和保护状态。
- 独立合成活动查询与 `request_mypage_chara` 使用[同一周期和倍率](WEEKDAY_BATTLES.md)。单独的 `request_mypage_chara_stockchara` 只带库存。`request_CharaParameter` 按 `em_id` 读取已发布定义，不创建武将。

### 武将说明

长按编成队长时，MyPageCharaStatusDetailTask 直接读武将参数的说明标志和未知状态（0x668ED0–0x668EE0）。点「武将説明」才经 DescriptionStart 发 `request_chara_description`（0x670F5C）。新得武将、库存、图鉴、独立参数和状态均要求 `has_description` 为真且正文是非空白字符串。A103bookbtn、A103description 核对过隔离档 5379 的按钮及正文，未把试验文本写入资料库。

### 觉醒和更改外观

原包日文 `mypage_msg.txt` 第 63、180 行为「覚醒合成」，第 844–854 行为「容姿変更」，包含使用外观变更券和免费解除的说明。[2024 年玩家双六记录](https://note.com/4ramak1/n/nafc99a29647f)也提到用券改为低星外观。MyPageChara 将外观页注册为子菜单 10。StockChara.getModelId（0x6D750C–0x6D7548）优先读取已选外观，再取有效觉醒模型，最后取基础模型。切换显示不等于改变觉醒等级。

武将身份由 characters 保存。character_models 按同一个武将 ID 保存 model_id、awake_model_id 和可空的 costume_model_id。外观候选只取显式关联并检查资源完整性。新卡默认不选换装，服务端使用 0，传给客户端为 -1。character_instance_nodes 按玩家、武将和序号保存实际选择。原包接口返回 modelIdList。

`UpdateCostumeChangeButton`（0x662778–0x6627D8）排除当前和自然显示的模型，后者计入已生效的觉醒。列表从玩家存档读取 `costume_change_ticket`，0x6602CC 在有券时发直接变更请求。锁定存档后校验本人实例、模型和券数，在同一事务扣一张并保存。原样重发时若已是目标外观则不再扣券，解除不消耗也不退券。A103ticket 至 A103zero 验证服装券由 1 变 0，重进后可解除。原服道具号与发券途径仍未核实，本服未自动发券，订单价格沿用零。

StockChara.is_first 与 isCharaModelAwake 影响容姿変更的可选状态。原版 0x743E40–0x743E94、0x74FB38 在初得标记为真且尚无觉醒外观时将候选置灰。仅对已配置独立换装模型的库存投影解除该限制，保留首次获得回执和图鉴发现。实测 B91list、B91wearDone、B91after、B91canceled。5379 的原包调用顺序为 request_chara_costume_list → request_costume_change_bill（payment=0，costume_change_id=305378）→ SDK → request_costume_change_bill_apply。NetworkManager 0x6C1184 和 0x6D03E4 保存并传回 em_id、serial_no、线上的外观编号三项。确认后实例模型为 305379。再次进库存可见，免费解除后回到原形态。

[已核立绘和条件](COSTUME_EVIDENCE.md)来自原版海报与纪念版对照。服务端仅在达到资料中 appearanceAt 对应的觉醒等级后把觉醒模型写入实例回包。没有触发条件的觉醒立绘仍可配置和预览，未激活时回传 0。自动觉醒、合成、进化、库存和编队使用同一条件。玩家选取的外观仍优先显示。

## 社交与不可达分支

[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)记录邀请 ID。NetworkManager.RequestInviteCode、INetChkInviteCode 和 INetReqAddInviteMobatomoList 第 16–69 行提供协议依据。使用存档公开号查找邀请对象，不接受本人。SDK 上报 `mobafriend` 是 JSON 整数数组字符串。项目暂按 UTC 日对最多 100 个编号去重计数，不向外部用户发送邀请，不直接建立好友关系或发奖励。队伍查询复用[真实队伍数据](FORMATION_LIVE.md)。

`request_stock_add` 属于旧教程。MyPageChara.isGetTutorialBoss 在 0x549CE4 只对 POWER_UP（进度 4）检查武将 381 是否已持有。缺少时 0x549C2C–0x549C3C 才请求等级 13。MyPageCharaEvolution.Start 在 0x5519C8–0x5519D8 将初始 Step 设为 41，未进入 Step 0 的旧发放。当前[新版教程](FIRST_PLAY.md)从 1 进入 8、9，且模型与图鉴资料无法确证 381 的对应形态。关闭该入口，不把固定参数作为发放授权。

测试入口为 `tests.test_activity_home`、`tests.test_secondary_live` 和 `tests.test_weekday_battles`，使用签名请求、临时 MySQL 及隔离存档。
