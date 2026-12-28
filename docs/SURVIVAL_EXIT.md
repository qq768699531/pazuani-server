# 生き残り戦中途退出

## Android 6.3.0 的调用顺序

以下地址来自项目提供的 ARM64 客户端。网页检索未找到同版生存战主动退出的奖励规则。

1. GamePuzzle 在 0x51F814–0x51F82C 打开 CGameSurvivalContinue。0x53E8E4–0x53E8F0 初始化为 COMMUNICATE，0x53F490 发送 INetReqSurvivalAreaClear，0x53F408 调用 addReward 后回到 IDLE。故玩家决定是否继续时已经确认了本关奖励。
2. CGameSurvivalContinue.push_escape 在 0x53F778 打开确认窗。确认后 0x53F5E0–0x53F5FC 把 m_pushButton 设为 ESCAPE（1）并结束窗口。GamePuzzle 在 0x5203BC 检查 is_end，在 0x5203D0 检查 is_go_next。选择退出后跳至 0x52310C 的 CLEAR_END（47）。枚举见 dump.cs 第 30375、31133、31141 行附近。
3. MyPageResult_methods.txt 第 1054–1055 行按生存战模式创建 INetReqBattleClr。INetReqBattleClr_methods.txt 第 19–50 行写入区域号和模式。MyPageResult.survivalUserUpdate 在 0x5F17C8–0x5F17E8 按难度查找已有周数，0x5F1820–0x5F1840 把当前区域下标加一。未到末关时发送原周数和已过关数，末关时周数加一，已过关数归零。

## 服务端处理

只有已确认当前关奖励的场次可以在本关结算。按项目规则，中途退出仅列出已经到账的逐关奖励，不再发钱，不发全程经验，不增加完成周数。沿用战果页的助战确认和战后上报。结算重传读取同一份收据，已结束的场次不能续关或断线恢复。再从首关开始须重新扣士气。末关照常结算[全程奖励](CHALLENGE_BATTLES.md)。

[签名请求测试](../tests/test_survival_exit.py)覆盖第二关后主动退出、提前请求、重复结算、周数与已过关数确认、续关拦截和下一轮重新扣费。
