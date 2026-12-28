# 生き残り戦中途退出

## Android 6.3.0 的调用顺序

以下地址来自项目提供的 ARM64 客户端。网页检索未找到同版生存战主动退出的奖励规则。

1. GamePuzzle 在 0x51F814–0x51F82C 打开 CGameSurvivalContinue。0x53E8E4–0x53E8F0 初始化为 COMMUNICATE，0x53F490 发送 INetReqSurvivalAreaClear，0x53F408 调用 addReward 后回到 IDLE。故玩家决定是否继续时已经确认了本关奖励。
2. CGameSurvivalContinue.push_escape 在 0x53F778 打开确认窗。确认后 0x53F5E0–0x53F5FC 把 m_pushButton 设为 ESCAPE（1）并结束窗口。GamePuzzle 在 0x5203BC 检查 is_end，在 0x5203D0 检查 is_go_next。选择退出后跳至 0x52310C 的 CLEAR_END（47）。枚举见 dump.cs 第 30375、31133、31141 行附近。
3. MyPageResult_methods.txt 第 1054–1055 行按生存战模式创建 INetReqBattleClr。INetReqBattleClr_methods.txt 第 19–50 行写入区域号和模式。MyPageResult.survivalUserUpdate 在 0x5F17C8–0x5F17E8 按难度查找已有周数，0x5F1820–0x5F1840 把当前区域下标加一。未到末关时发送原周数和已过关数，末关时周数加一，已过关数归零。

## 服务端处理

按用户确认的项目规则，survival_area_clear 逐关记录両，其他道具仍按原时点发放。只有已确认当前关奖励才能主动撤退。全通和主动撤退均由 battle_clr 在写入结算收据的同一个事务内一次发放已记录的両，重传读取原收据。両在 survivla_get_item 逐关展示，get_money 保持 0。主动撤退不发全程经验，不增加通关次数。

断线后仍在恢复期内可继续。过期后首次读取主页时在本人存档锁内补发已过关的両，清除该过期记录。未先回主页直接重开，也在新场次覆盖旧记录前补发。已过关后主动从首关重新开始同样补发。没有完成首关时重传开战请求仍沿用原场次，不重扣士气。过期和重开均不增加通关次数或全程经验。见[未结算奖励回归](../tests/test_survival_pending.py)。

[签名请求测试](../tests/test_survival_exit.py)覆盖第二关后主动退出、提前请求、重复结算、周数与已过关数确认、续关拦截和下一轮重新扣费。

## 断线恢复与过期核对

Android 6.3.0 的 GamePuzzle_methods 第 891、2224 行调用 GameSaveDataSave。GameDirector_methods 第 3785–3831 行写战斗保存标志和 BattleSaveData，BattleSaveData/Header 第 120–121 行保存当前 m_battleSequence.return_key。TitleDirector_methods 第 367–448 行在本机有战斗存档时取出该键，INetReqBattleReturnCheck_methods 第 24–31 行按字符串发送。TitleDirector 第 159–176 行读取 battle 和 bigboss。该查询只判断续战资格，生存战补发由随后的主页读取或重开处理。

[签名回归](../tests/test_survival_pending.py)按第二关返回的实际键检查过期前后和重开后的续战资格。测试额外用 request_update_money 查看入账时点，另让过期主页刷新和首关重开同时到达以检查重复发放。这两项是测试手段，不代表客户端会按该顺序发送余额请求或并发开战。

[原服 UTAU 联动公告](https://www.racjin.co.jp/pazani/chara/UTAU/index.html)给出 2015 年生残り戦的活动期间，未说明断线恢复期或补发时机。[玩家问卷](V63000_PLAYER_FEEDBACK.md)中 K07、K12、W07、W08 对强敌战恢复与中断的回忆不能推导生存战过期规则。24 小时沿用项目设置，补发按用户确认的规则执行。

## 续关、末关与战后任务

Android 6.3.0 的 GameDirector 在 0x78F2F8 先调 setNextArea，再于 0x78FD40–0x78FDC8 按新下标读 stage_data，沿用助战 ID，续关传 del_item=0。last_area 取 isBossArea 的返回值，0x7A7BDC–0x7A7BEC 比较当前下标与 em_stage_num 减一。续关成功后 0x78F490–0x78F56C 替换当前战斗序列和区域数据。

MyPageResult 在 0x5EB8DC、0x5EFC3C–0x5EFC70 依次创建战果请求、战后任务请求并调用 survivalUserUpdate。INetReqMissionUpdateBattleParam 在 0x6CB174–0x6CB1D4 遍历当前序列各波的 slot_array，逐个写 BattleSlot.chara_id 到 defeat_enemy_array。测试中的消珠与连锁计数是隔离玩家操作样例。原服公开资料与玩家问卷未确认生存战对任务进度的贡献，本次仅验证上报顺序和响应，未变更计分。

两个新玩家分别首次完成同一课程时，临时 MySQL 8 复现两处死锁。逐关领奖时，一方等待道具表，另一方等待重写战斗记录。全通结算时，两方同时在空区间插入各自的 survival.wins。两种请求均在开启事务前进入已有的战斗写入队列，单次请求提交后立即释放，玩家思考、消珠和等待网络期间不持锁。

## Android 6.3.0 模拟器实测

使用仓库既有 MobageSDK-startup-fix 测试包和独立 MySQL 存档，完成教学后从本阵进入活动，选择无助战并实际滑动消珠。首轮在第三关胜利后出现 DATABASE_NO_RESOURCE，battle_clr 返回业务码 400。原先测试把最后一关的编号当成了战果请求的编号。

GameDirector 在 0x78ED5C–0x78EDB0 首次入战写 GlobalWork.m_areaId。续关从 0x78F490 更新敌方与区域，0x78F6E4 进入步骤 18，经 19 回主循环，跳过首次写入。MyPageResult 在 0x5EB858 读取保留的首关编号。战果校验课程入口，实际进度、奖励和战后任务取存档中的当前关。

修复后重走三关。实发 survival_event_start 的 area_id 依次是 63101、63102、63103，只有首次发送 useStamina，area_id=-1、cam_mode=true、use_stamina=3。每关 survival_area_clear 的 area_index 依次为 0、1、2。末关后先请求 mypage、my_friend_data、equip_data、chara_boost_data，再按以下顺序上报。

1. battle_clr 的 btlclr_json 是字符串 `{"area_id":63101}`，b_survival=1、b_sugoroku=0、sugoroku_id=0、puzzle_mission_clear_num=0、medal_boost_rate=1.0。
2. mission_update_battle_param。
3. survival_user_update 的 times=1、stage_num=0。
4. 确认两页奖励后请求 mypage、support_bonus 和 num_stock_chara，返回活动页。

实测起始 1000 両，三关分别取得 50、55、60 両。逐关入账后 mypage 已含 165 両，MyPageResult 0x5F06B8–0x5F0760 又将 survivla_get_item 中类型 3、编号 9 的数量交给 ReqMoneyAdd，MyPageCockpit 0x5C2894–0x5C28B4 加到显示余额上。战果页显示 1330，回活动页同步为 1165。第二页显示铜钥匙和小型说服道具。此处记录的是实测现象，原服入账时点未证实。

## 调整入账时点后的实测

上述 1330 両为修改前现象。修改后仍用同一测试存档，1165 両时第一关确认战术撤退，战果页与活动页均为 1215 両，times=1、stage_num=1。再从首关全通，战果页及活动页均为 1380 両，保留三条奖励明细和 10 经验，times=2、stage_num=0。过期与重开使用隔离服务端测试验证。

## 断线、过期与重开实测

6.3.0 桥接包进入第二关后强停，再启动经过 battle_return_check 自动续战。首关 50 両仍在记录中，余额 11000。再次强停，仅将隔离服时钟推进 86400 秒。重启时返回标题，进入主页后记录清除，余额 11050。再次进入第二关，通过休战菜单「諦める」返回，未观察到独立放弃请求，余额仍为 11050。重新从首关开战后余额 11100，新场次奖励为空，回活动页仍为 11100。此处重开沿用项目补发规则。战中放弃提示与关间主动撤退不同，不能仅据主页刷新推断客户端做了何种选择。

## 第三关的两条补发路径

6.3.0 桥接测试包，隔离档已完成教学，士气 20、余额 11000 両。从生存战中级进入，三次 survival_event_start 对应 area_id 63101、63102、63103，del_item 依次为 1、0、0，last_area 依次为 0、0、1。两次 survival_area_clear 的 area_index 为 0、1，分别确认 50、55 両。

1. 第三关右上手掌 →「諦める」→「本当に諦める」→ OK。回到活动仍为 11000，两关记录保留。重新从首关出战后余额 11105，新场次奖励为空。
2. 再过前两关，第三关强停。仅推进隔离服 86400 秒，重启经 battle_return_check 回标题。首次进入本阵余额 11210，旧记录清除。强停后再次登录仍为 11210，未重复补发。

见 artifacts/duo19/server23.log、B23first.png、B23again.png、B23third.png、B23paid.png、B23repeat.png。补发遵循用户指定规则。
