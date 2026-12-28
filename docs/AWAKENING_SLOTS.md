# 觉醒时继承加护槽

[法米通 2013 年的报道](https://app.famitsu.com/20130419_154266/)介绍同形态觉醒与狸素材。[2024 年的玩家记录](https://note.com/4ramak1/n/n3738307aaa79)提到培养活动武将时提升觉醒值、开放加护槽。槽位具体计数来自 Android 6.3.0 客户端。

## 原包依据

- `MyPageCharaAwake_methods.txt` 第 438、472–487 行分别调用 GetAddAwakeLv 和 addToGraceNum，随后用 SetStatusGraceAddToNum 展示开槽数。加护合成页 `MyPageCharaGrace_methods.txt` 第 446–458 行调用相同的槽位计算。
- `MaterialList.addToGraceNum` 在 ARM64 0x7517B0–0x7517CC 跳过不同武将编号的素材。0x7517E8–0x751810 对无槽素材检查 isGraceSynthesis。0x751818–0x75183C 对合格无槽素材加一，有槽素材加二，0x751868–0x751884 再以主将剩余槽位为上限。狸不贡献槽位，带有已装备效果的素材仍受[现有保护规则](GRACE_LIVE.md)限制。
- `MyPageCharaAwake` 在 0x54AFF4–0x54B010 将 GetAddAwakeLv 作为 SetStatus 的 addAwakeLv 参数。0x54B0B4–0x54B148 检查主将 isGraceSynthesis 和本次可新增的加护槽数。能开槽时 0x54BC2C 调用 INetReqGraceSynthesis，否则 0x54BC54 调用 INetReqAwakeSynthesis。两个请求都写入 synth_json 并读取 SynthesisResponse。开槽时必须在 new_param 同时返回预览的觉醒增量。MyPageCharaGrace 在 0x556A78–0x556A94 也传入同一个觉醒增量。
- 0x751590、0x7515E8–0x7515F0 从主将当前觉醒值累加每份素材的觉醒值加一。0x7511FC–0x751214 以该总数乘主将 awake_param.cost 计算费用。0x7514BC–0x7514D8 仅对预览的等级增长按 99 封顶。上述 2024 年玩家攻略也记录了两张六星 +49 同款武将合成 +99 并开启一槽的操作。
- `MyPageCharaGrace_methods.txt` 第 708–738 行组装材料并调用 `INetReqGraceSynthesis`，其第 25、61 行写入 synth_json 并读取 SynthesisResponse。`dump.cs` 第 69738–69756、72011–72016 行确认主将与素材由 char_id、serial_no 定位，new_param 为 StockChara。结合以上 addToGraceNum 的比较，同款判定只比较 char_id，后台校正名称或图鉴号不会将同一武将拆成两种素材。合成响应的 book_no 与库存一样取当前图鉴号。

混合素材也走同一条请求。6.3.0 的 `MyPageCharaAwake_methods.txt` 第 736–780 行先把已选素材放入同一个 `synth_json`，再按有无新增槽位选接口。可用的狸参与觉醒和计费，只有同款副本参与开槽。先前 `grace_synth` 对整批材料检查是否同款，导致合格的混合选择被拒绝。现在按觉醒资格检查全批，再用副本计算槽位。仅有狸不能开槽。已满觉醒时仍只允许用副本开槽。法米通的报道确认狸的星级限制和一次最多五份素材，[玩家问卷](V63000_PLAYER_FEEDBACK.md)未涉及混选。

## 签名验证

[新档回归](../tests/test_awakening_slots.py)通过三次普通合战 2001 得到三名熱血足軽。先将两名合成 +1、一槽，再以此为素材觉醒剩下的一名。两次均按原包发送 grace_synth。第二次应得到 +2、两槽，空槽的效果编号均为 -1。重读库存只剩主将。另测接近上限时按素材完整计费、觉醒值封顶和失败重试不重复扣款。

## 模拟器请求顺序

Android 6.3.0 桥接测试包进入「武将」后依次请求 mypage_chara、mypage、equip_data、evo_item_stock。选择「覚醒合成」，以 5 号弁丸序号 0 为主将、同号序号 1 为素材。界面预览 +1、槽位 0→1、费用 100 両。实发 grace_synth，随后当前活动触发 awake_event_reward。确认结果后依次刷新 equip_data、mypage_chara_stockchara、num_stock_chara、mypage。旧实现扣去 100 両并消耗素材，只开槽，结果页未显示预览中的 +1。因此验收时要同时检查结果页、库存、编队与余额。

同一测试模块还覆盖首张掉落后校正名称和图鉴号，再用新掉落的两张副本依次做加护、觉醒合成。此前加护合成返回错误码 400。修复后每次消耗一张，槽数依次为 1、2，两次合成回包都与重读库存一致。

修复后桥接包复测同一组合，结果页显示 +1，HP 从 148 到 153，攻击从 128 到 133，回复从 127 到 132。库存由 4 减至 3，余额由 11200 降至 11100。再以 25 号序号 0 强化同一主将，发 synth，返回后升至 2 级，库存剩 2，余额 11000。

## 混合觉醒到进化实测

6.3.0 桥接包、教学完成隔离档，预置 11000 両、弁丸副本、铜狸、高等级强化素材及两种进化素材。主将为 5 号序号 0。「覚醒合成」先选铜狸（788，序号 0）再选副本（5，序号 1），界面预览 +2、槽位 0→1、200 両。确认后 grace_synth 的 synth_json.material 按此顺序包含两者，随后 awake_event_reward。结果 +2，HP 148→158，攻击 128→138，回复 127→137，库存从 4 减至 2。只有同名副本计入开槽。

随后「強化合成」选择 4 号序号 0（隔离档等级 40），synth 后主将从 1 级升至 20 级，库存剩 1。进入「進化合成」后依次 evo_chara、evo_chara_id（em_id=5，awake_lv=2）、evo_compo。material_array 是 JSON 字符串，实际两项均为 item_type=2、item_sn=-1，item_id 为 1021、1022。强化与进化各扣 100 両，最终 10600 両。重新进入编成显示进化后的 1 级总大将、消耗 6、队伍 HP 328。截图在 artifacts/duo19 的 A21preview、A21plus、A21lv20、A21evopre、A21evo2、A21equipped，日志为 server21.log。
