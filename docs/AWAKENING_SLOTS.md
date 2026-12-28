# 觉醒时继承加护槽

[法米通 2013 年的报道](https://app.famitsu.com/20130419_154266/)介绍同形态觉醒与狸素材。[2024 年的玩家记录](https://note.com/4ramak1/n/n3738307aaa79)提到培养活动武将时提升觉醒值、开放加护槽。槽位具体计数来自 Android 6.3.0 客户端。

## 原包依据

- `MyPageCharaAwake_methods.txt` 第 438、472–487 行分别调用 GetAddAwakeLv 和 addToGraceNum，随后用 SetStatusGraceAddToNum 展示开槽数。加护合成页 `MyPageCharaGrace_methods.txt` 第 446–458 行调用相同的槽位计算。
- `MaterialList.addToGraceNum` 在 ARM64 0x7517B0–0x7517CC 跳过不同武将编号的素材。0x7517E8–0x751810 对无槽素材检查 isGraceSynthesis。0x751818–0x75183C 对合格无槽素材加一，有槽素材加二，0x751868–0x751884 再以主将剩余槽位为上限。狸不贡献槽位，带有已装备效果的素材仍受[现有保护规则](GRACE_LIVE.md)限制。
- `MyPageCharaAwake_methods.txt` 第 780 行发起觉醒合成。`INetReqAwakeSynthesis_methods.txt` 第 25、60 行写入 synth_json 并读取 SynthesisResponse。服务端应在 new_param 中分别返回觉醒等级与新槽位。
- `MyPageCharaGrace_methods.txt` 第 708–738 行组装材料并调用 `INetReqGraceSynthesis`，其第 25、61 行写入 synth_json 并读取 SynthesisResponse。`dump.cs` 第 69738–69756、72011–72016 行确认主将与素材由 char_id、serial_no 定位，new_param 为 StockChara。结合以上 addToGraceNum 的比较，同款判定只比较 char_id，后台校正名称或图鉴号不会将同一武将拆成两种素材。合成响应的 book_no 与库存一样取当前图鉴号。

## 签名验证

[新档回归](../tests/test_awakening_slots.py)通过三次普通合战 2001 得到三名熱血足軽。先将两名用于加护合成，再以所得的一槽武将为素材觉醒剩下的一名。修复前只开一格。修复后觉醒等级为 1、加护槽为 2，两个空槽的效果编号均为 -1。重新请求库存，只有主将留下并保留两槽。

同一测试模块还覆盖首张掉落后校正名称和图鉴号，再用新掉落的两张副本依次做加护、觉醒合成。此前加护合成返回错误码 400。修复后每次消耗一张，槽数依次为 1、2，两次合成回包都与重读库存一致。
