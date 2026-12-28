---
name: pazuani-server
description: 在 pazuani-server 中排查 Android 6.3.0 原包与服务端的协议差异、补齐玩法、定位探索黑屏或执行签名接口回归。适用于 v63000 服务端开发和阶段交接。
---

# Pazuani 服务端开发

从仓库根目录执行命令，先读 `AGENTS.md` 和本次任务。以下路径相对仓库根目录。当前玩法恢复阶段暂不处理支付。按当前任务确认范围，历史推定和历史设备实验不自动构成新授权。

## 先缩小范围

- 用 `git status --short -b`、`git log -3 --oneline` 看当前状态。用 `rg` 在 `docs/V63000_ROUTES.md` 和 `docs/V63000_TDD.md` 定位接口。进度表含历史快照，以 `src/game/signed_dispatch.py`、实际处理函数和可达测试为准。路由已开不代表玩法已完成。
- 一次选择一个有玩家可见结果的缺口。从入口追到操作、结算和重新读取。优先检查原包直接发出的下一条请求会否被拒绝、同一状态在两个界面是否一致、重试是否重复扣发。
- 用户要求并行时，按互不重叠的调用链分工。共享文件指定一人汇总。子任务只回报新证据、失败与通过的用例、改动文件、待确认项。只由主任务统一回归和提交。

## 原包证据

网页优先查原服公告、攻略、截图和玩家记录，保留链接和适用版本。具体逻辑核对项目提供的 `../pazuani-decompile/Pazuani-6.3.0/`，不要把字段名等同于实际行为。

1. 在 `dump_project/Assembly-CSharp/` 查请求类、响应模型、枚举和字段偏移。
2. 在 `evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps/` 查对应 `INetReq*_methods.txt` 和调用它的界面类。记录入口、序列化、回调读取、条件分支、状态写回。重点区分 JSON 字符串和数组、布尔与整数、协议编号与资源编号。
3. 伪代码有空条件、跳转丢失或参数错位时，对照 `Pazuani-assets/resources/lib/arm64-v8a/libil2cpp.so` 同版本 RVA。只读核对，测试走服务端。结论写入对应专题，明确区分原包事实、外部资料、用户指定及未确认项。

## 按问题选读

| 问题 | 首选文档（docs/） | 起点测试（tests.test_ 前缀） |
| --- | --- | --- |
| 探索首次黑屏、切图 | QUEST_PRELOAD_TRACE.md、QUEST_CONTRACT.md | quest_contract、quest_map_assets、quest_maps |
| 走格、守卫、钥匙、技能 | QUEST_V63000.md、QUEST_KEYS.md、QUEST_ABILITIES.md | quest_campaign、quest_guard、quest_keys、quest_abilities |
| 双六、好友、首页 | BOARD_FRIEND_STEPS.md、BOARD_HOME.md | board_friend_steps、board_home、quest_greetings |
| 普通合战与掉落 | BATTLE_LIVE.md、BATTLE_DROPS.md | normal_campaign、battle_drops、battle_drop_slots |
| 协战与生存 | RAID_COOP.md、SURVIVAL_EXIT.md | raid_coop、survival_exit、challenge_live |
| 强化、觉醒、加护 | SYNTHESIS_BONUS.md、AWAKENING_SLOTS.md、GRACE_LIVE.md | synthesis_bonus、awakening_slots、grace_live |
| 待机室与出售 | STORAGE_RETURN.md、AWAKENED_SALE.md | storage_return、awakened_sale、stock_live |

**探索首进仍未根治。** 除非有新证据，不复试预下载首图或全图、改变传输封装、延迟回复、重复进图、公告跳转及战斗恢复。清单下载只写盘，建格需内存中的 TextAsset。原包只检查一次队列。区分固定首图冷启动、助战期间换图、移动后好友同格、守卫战返回。提出新方案前，指出哪个参数被哪个分支读取、会在哪一帧前改变什么状态。未找到新路径就记录限制，继续独立玩法。不能把 50 图服务端通过写成客户端黑屏已消失。

## TDD 与回归

复用 `tests/test_simulated_routes.py` 的 SignedRequestCase.post 或 `tests/test_board_events.py` 的 BoardEventCase.act。从新档通过签名 HTTP 入口先复现失败，再修实际分支。按影响补测重复请求、跨玩家隔离、失败回滚或重读余额。测试桩只进隔离测试。用例精确断言经验或掉落时控制随机来源。

从仓库根目录运行随附脚本，支持模块、类或方法。它会设置 Python 路径，复用项目的临时 MySQL 机制，按用例 ID 去重。示例仅演示调用，按改动选择模块。

```powershell
$runner = ".agents/skills/pazuani-server/scripts/regress.py"
python $runner tests.test_quest_maps.QuestTests.test_explicit_map_and_moves
python $runner --list tests.test_quest_maps tests.test_quest_contract
python $runner --final tests.test_quest_maps tests.test_quest_contract
```

`--final` 先编译再统一运行。图鉴变更另含 character_inventory 和 character_definitions。启动、未知路由、协议日志分开记录。跳过与失败单列，修正后只补跑受影响项。交接只写本轮已验证行为、原版证据、推定和限制、去重测试结果及提交状态。避免逐轮累加测试总数。
