# 编队总大将与后排空位

[玩家的强敌战记录](https://note.com/4ramak1/n/n3738307aaa79)展示自军与助战搭配，未说明空位的处理。槽位规则依据 Android 6.3.0 原包。

## 原包行为

- MyPageEquip.ChangeTable 在 0x5CCF5C–0x5CCF78 建立新队时，第零格复制当前总大将，其余位置调用 GetEmptySlot。
- `MyPageCharaFormation.cs` 的 m_charaSlotSelectNo 位于 0x6C。取消上阵时，0x554EEC–0x554EF0 读取这个序号，为零直接跳过清空操作。其他位置可在 0x554F20 创建空位。对应 `MyPageCharaFormation_methods.txt` 第 939–954 行。
- `MyPageCharaFormation_methods.txt` 第 155–178 行构造变更列表。INetSetEquip 提交选中的表号和各槽位的武将编号、序号，成功后不读取正文。`mypage_msg.txt` 第 1036 行说明第一队总大将同时是饭屋武将。

## 服务端处理

保存时检查当前出战队和本次变更的队伍。出战队必须有总大将，其他队伍允许整队留空，但若已有队员，第零格就必须是武将。后排允许保留空位。服务端以 HTTP 409 拒绝不符合该规则的队伍，并回滚本次切队和饭屋状态。这一错误处理沿用项目的[编队约定](FORMATION_LIVE.md)。

[新档签名回归](../tests/test_formation_leader.py)先切到第二队，再尝试只把第一队总大将放在第二格，分别覆盖保留当前队伍和同时切回第一队。两次请求都应失败，原有队伍与饭屋武将保持不变。[已有回归](../tests/test_formation_live.py)验证第二格为空、第三格有武将的合法队伍仍能保存。
