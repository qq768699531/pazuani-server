---
name: pazuani-server
description: 在 pazuani-server 中核对 Android 6.3.0 实发请求、补齐玩法、排查结算和并发问题、执行签名回归与实际客户端验收，使用模拟器快照回退复测。适用于 v63000 服务端开发和阶段交接。
---

# Pazuani 服务端开发

从仓库根目录执行命令，先读 `AGENTS.md` 和本次任务。以下路径相对仓库根目录。当前玩法恢复阶段暂不处理支付。按当前任务确认范围，历史推定和历史设备实验不自动构成新授权。

## 协议返回码与接口参考

- 单封邮件出现业务错误可能跳过原包全局菜单标志清理。用户已确认余额、道具和武将放不下均保留整封，批量顺序跳过，失效 UID 统一显示通知。校验真实发放增量、重新进入邮箱的未读数和关闭后底栏请求。存档缺失及配置错误仍明确拒绝。详见[邮件规则](../../../docs/MAIL_LIVE.md)。

- 先区分具体页面的专用分支与通用错误窗。MyPageMail 遇到非零 id 会进入通用错误窗。按用户规则，满仓可读正文，明确未领取，批量跳过整封赠将邮件。不要把预览算成已发放。收藏武将被当作消耗素材时检查 RETCODE_FAVORITE_ERROR，不能将编队保护、素材缺失等错误一并映射。

- 先查[原包枚举与场景表](../../../docs/V63000_RESPONSE_IDS.md)。协议枚举类型、成员拼写和数值与目标客户端保持一致，包括原有拼写错误。服务端直接引用 `NETWORK_RESPONSE_ID` 成员，不写裸数字，不把 HTTP 状态或 RESPONSE_CALLBACK_ID 当业务码。
- 从调用入口追到响应头判断、按钮、错误窗口、重试和重新读取。枚举存在只能证明名称与数值。逐条记录正常、资源不足、容量上限、期间外、重复请求等实际可达分支。没有原包依据的分支先询问，不虚构新值。
- 先用签名接口断言 HTTP、头部 id、数据和事务副作用，再用原包验证提示、确认后去向、重登重试。新增场景同步更新 V63000_ROUTES.md 的返回值参考及对应测试。运行 tests.test_network_response 核对原包、文档和实现。
- 赠将与目标推进同一事务。满仓转邮件，满仓开信时须保留未读及附件。邮箱 300 封与武将栏容量分开验收。覆盖单领、批量、后台标记已读、过期淘汰和请求重试。详见[觉醒流程](../../../docs/BOARD_EVENTS.md)。

## 先缩小范围

- 用 `git status --short -b`、`git log -3 --oneline` 看当前状态。用 `rg` 在 `docs/V63000_ROUTES.md` 和 `docs/V63000_TDD.md` 定位接口。进度表含历史快照，以 `src/game/signed_dispatch.py`、实际处理函数和可达测试为准。路由已开不代表玩法已完成。
- 一次选择一个有玩家可见结果的缺口。从入口追到操作、结算和重新读取。优先检查原包直接发出的下一条请求会否被拒绝、同一状态在两个界面是否一致、重试是否重复扣发。
- 用户要求并行时，按互不重叠的调用链分工。共享文件指定一人汇总。子任务只回报新证据、失败与通过的用例、改动文件、待确认项。只由主任务统一回归和提交。

## 原包证据

功能逻辑先查项目提供的 `../pazuani-decompile/Pazuani-6.3.0/`，再对照原服公告、攻略、截图和 `docs/V63000_PLAYER_FEEDBACK.md`。缺资源、文本时先查网页。保留出处和适用版本。问卷回忆不能单独确定数值、发奖时点或异常处理。证据不足先问用户。

1. 在 `dump_project/Assembly-CSharp/` 查请求类、响应模型、枚举和字段偏移。
2. 在 `evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps/` 查对应 `INetReq*_methods.txt` 和调用它的界面类。记录入口、序列化、回调读取、条件分支、状态写回。重点区分 JSON 字符串和数组、布尔与整数、协议编号与资源编号。
3. 伪代码有空条件、跳转丢失或参数错位时，对照 `Pazuani-assets/resources/lib/arm64-v8a/libil2cpp.so` 同版本 RVA。追字段最后一次写入，检查续关、恢复和主动撤退是否跳过初始化。结论写入对应专题，区分原包事实、外部资料、用户指定及未确认项。
4. 从调用者追到实际写包。构造参数可能在序列化时省略，同帧创建的请求也可能逐个发送。核对中间的主页、库存和阵容刷新。成功用例从上游响应、客户端写包分支或脱敏实发记录取值。不要从服务端校验反推参数，也不要给原包没有的请求增加场次号。

## 必须进行客户端实测

先按[模拟服定义核对](../pazuani-client/references/android-validation.md#模拟服启动前核对定义)准备隔离库。原始种子用于验证还原过程。模拟器使用同步后的目录，核对本次改动所依赖的其他定义，再开始测试。核对工具的回归入口为 `tests.test_client_catalog`。

每项影响游戏行为的改动都要配合实际客户端走通相关流程。可用模拟器、专用测试机或驱动实际客户端的自动化。先列出改动与对应的界面操作、预期结果，再做服务端 TDD 和客户端验证。并行时由一人协调设备与部署，其他人核对原包、写失败用例和查锁。分别说明包版本、桥接改动、测试服与正式服的验证范围。

实际操作、界面判定和快照回退使用 [pazuani-client](../pazuani-client/SKILL.md)。测重试时保留服务端已提交状态，测冷启动时从真实冷态开始。无法完成实测时明确标为待验收。

先记录界面动作、请求顺序、业务码、余额和回到主页后的读数。HTTP 200 也可能带业务错误。实测失败而回归全绿时，先用实发请求重现失败，再修服务端并重走原流程。验证奖励时同时检查逐关明细、动画增量、实际入账和重新读取，避免把显示叠加误判为重复发奖。

## 从画面追到回包

- 入口缺失先核对独立按钮、底栏优先级和活动列表各自的读取条件。强敌主屏用 `home_param.btn`，显示期限取用户指定的生存战周末日期。显示日期不触发重置。检查教学中、活动不可用和跨周三个分支。
- 对齐协议索引、界面标签、区域 ID、内部等级和存档键。强敌难度从 0 开始，内部等级从 1 开始。用同一关串起列表、准备、开战、上报和战果，不能只改标签或套用到生存战。
- 遇到数值或画面差异，先查原包最后一次计算。固定血量需对照准备页、棋盘当前值和上限，避免重复加等级成长。双六背景需对照首格、倒数第二格、末格的覆盖范围。只通过原包已有回包字段适配。
- 网页、纯文本邮件和 Unity 消息使用不同的渲染方式。先确认接收方是否解析换行和格式标记。网页读取配置前校验访问权限，对动态文案转义。客户端网站或端点仍指向旧服务时，允许直接替换对应地址，再核对原入口实发请求，见[异常定位](../pazuani-client/references/android-validation.md#异常定位)。

### 战斗数值与战败分支

- 先分清新出战、恢复已有战斗和同请求重发。新出战按规则扣费，恢复和重发核对原收据及余额。验收再战必须先造成非致命伤害，满血首战看不出分母错误。按[客户端再战手顺](../pazuani-client/references/play.md#强敌与妖魔再战)核对同一目标。
- 6.3.0 的 `SetGameBattleData` 单读 `em_hpnow`，血条上限由 `BattleSlot.getHp` 按初值、等级成长和附加值计算。强敌和妖魔用 `battles.build(hp=完整生命, hp_now=剩余生命, …)`，战斗副本成长为零。先在 `tests.test_event_health` 比较准备页与按客户端公式算出的战斗值，覆盖再战零伤害和满血生存关。玩家武将另按 [StockChara 的单精度计算](../../../docs/GROWTH_LIVE.md)核对，不能照搬固定血量规则。
- 战败暗幕先查最后一条请求和异常栈。已扣士气的普通战斗中，原包即使放弃也读取 `shop_items[0].price`。主页同样可发 `item_id=-1`，须核对本人战斗状态。用户指定的 100 仅供显示，购买与扣款保持关闭。强敌、妖魔战败直接上报伤害。详见[复活药询价](../../../docs/SHOP_LIVE.md#战败时的复活药询价)。

## 按问题选读

| 问题 | 首选文档（docs/） | 起点测试（tests.test_ 前缀） |
| --- | --- | --- |
| 探索首次黑屏、切图 | QUEST_PRELOAD_TRACE.md、QUEST_CONTRACT.md | quest_contract、quest_map_assets、quest_maps |
| 走格、守卫、钥匙、技能 | QUEST_V63000.md、QUEST_KEYS.md、QUEST_ABILITIES.md | quest_campaign、quest_guard、quest_keys、quest_abilities |
| 双六、好友、首页 | BOARD_EVENTS.md、BOARD_FRIEND_STEPS.md、BOARD_HOME.md | board_events、board_friend_steps、board_keys、board_home、quest_greetings |
| 双六地图、周回信件与网页 | BOARD_EVENTS.md | sugoroku_background、sugoroku_pages、mail_live、news、news_route |
| 强敌入口、难度、固定血量 | CHALLENGE_BATTLES.md | home_event_buttons、tough_bp、event_health、challenge_live |
| 加护之道、曜日与钥匙关 | GRACE_ROAD.md、CHALLENGE_BATTLES.md | grace_battles、grace_live、weekday_battles、board_keys |
| 普通合战与掉落 | BATTLE_LIVE.md、BATTLE_DROPS.md | normal_campaign、battle_drops、battle_drop_slots |
| 妖魔再战与协战 | RAID_COOP.md | event_health、raid_coop、raid_live、raid_late |
| 银钥匙、到期续战、战败暗幕 | SILVER_BATTLE.md、SHOP_LIVE.md | silver_battle、puzzle_rules |
| 连续进化、开槽与宝珠继承 | GRACE_ROAD.md、GROWTH_LIVE.md | growth_live、character_synthesis |
| 生存战、撤退与补发 | CHALLENGE_BATTLES.md、SURVIVAL_EXIT.md | survival_exit、survival_pending、challenge_live、helper_rewards |
| 编队、饭屋、任务盖章 | FORMATION_LIVE.md、RESTAURANT_HOME.md、SECONDARY_LIVE.md | formation_live、restaurant、secondary_live |
| 强化、觉醒、加护 | GROWTH_LIVE.md、SYNTHESIS_BONUS.md、AWAKENING_SLOTS.md、GRACE_LIVE.md | growth_live、synthesis_bonus、awakening_slots、grace_live |
| 待机室与出售 | STORAGE_RETURN.md、AWAKENED_SALE.md | storage_return、awakened_sale、stock_live |

**探索首进仍未根治。** 除非有新证据，不复试预下载首图或全图、改变传输封装、延迟回复、重复进图、公告跳转及战斗恢复。清单下载只写盘，建格需内存中的 TextAsset。原包只检查一次队列。区分固定首图冷启动、助战期间换图、移动后好友同格、守卫战返回。提出新方案前，指出哪个参数被哪个分支读取、会在哪一帧前改变什么状态。未找到新路径就记录限制，继续独立玩法。不能把 50 图服务端通过写成客户端黑屏已消失。

## TDD 与回归

- 单人按原包队列重放。另测断线重发、同一素材争用、不同账号首次写入。用临时 MySQL 8 的同步点和 InnoDB 死锁记录定位锁顺序、索引扫描及空区间锁。先检查存档锁、规则读取与主键关联，确需复用写入队列时在开启事务前进入，提交后释放。
- 跨账号结算按固定顺序锁参与者。妖魔首次归零统一结算，迟报只读原目标的结果。友情点、战斗收据和奖励展示分别核对，不因客户端重发而重复发放。具体规则见专题，勿跨玩法套用。

复用 `tests/test_simulated_routes.py` 的 SignedRequestCase.post 或 `tests/test_board_events.py` 的 BoardEventCase.act。从新档通过签名 HTTP 入口先复现失败，再修实际分支。按影响补测重复请求、跨玩家隔离、失败回滚或重读余额。测试桩只进隔离测试。用例精确断言经验或掉落时控制随机来源。

从仓库根目录运行随附脚本，支持模块、类或方法。它会设置 Python 路径，复用项目的临时 MySQL 机制，按用例 ID 去重。示例仅演示调用，按改动选择模块。

```powershell
$runner = ".agents/skills/pazuani-server/scripts/regress.py"
python $runner tests.test_quest_maps.QuestTests.test_explicit_map_and_moves
python $runner --list tests.test_quest_maps tests.test_quest_contract
python $runner --final tests.test_quest_maps tests.test_quest_contract
```

`--final` 先编译再统一运行。图鉴变更另含 character_inventory 和 character_definitions。启动、未知路由、协议日志分开记录。跳过与失败单列，修正后只补跑受影响项。交接只写本轮已验证行为、原版证据、推定和限制、去重测试结果及提交状态。避免逐轮累加测试总数。

## 发布与交接

仅在有部署任务时按[服务器说明](../../../docs/SERVER.md)执行。由一人负责发布，其他人停止修改发布文件。

1. 比对正式服当前文件、仓库基线和已验收版本的摘要。摘要不同时先检查换行和实际内容，存在未解释的线上差异就先查清。上传后核对暂存文件与已测试文件一致。只发布需要的运行文件。
2. 改动难度编号、扣费或结算时，先只读检查受影响的未结算场次，切换前复核。按项目数据规则处理旧进度，不能重复发奖。保留原程序文件和恢复步骤，程序回滚不等于回退玩家账目。
3. 重启后核对运行文件、游戏、Directus 和镜像状态，验证公网版本、临时凭据及本次变更入口。网页核对正文和动态配置。不要用正式玩家试扣费或领奖。发布检查失败时按预案恢复并复查。
4. 分别报告隔离回归、游戏内实测、浏览器直连和正式服检查。列出实测起点、证据路径、未走通分支及原因。若分批上线后统一提交，核对提交中的运行文件与最后发布版本一致。
