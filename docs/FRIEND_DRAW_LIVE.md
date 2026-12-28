# 075、077 友情抽取和初始名单

## Android 6.3.0 协议

在原版 `Pazuani-6.3.0/evidence/unity-recovery/cpp2il-recovery` 下核对同版方法转储和 ARM64 调用。

- `MyPageGachaTop.communicate` 读取 075 `request_gacha_param2`。普通友情页 `CMyPageGachaPageFriend` 从 `friend` 取余额 `num`、免费标记 `lunch`、抽取数 `numExec` 和价格。余额与 006、066 共用同一份存档记录。
- `MyPageGachaTask.FriendGacha.GetCommunicaParam` 在 0x587EA8–0x587ED0 调用 `INetReqBillGacha`，传入 FRIEND、false、面板抽数和 -1。`NetworkManager_methods.txt` 第 1268–1309 行写出 077 `request_friend_gacha` 参数 `gacha_id=1`、`use_item=0`、`num=1/10`、`app_time=-1`。共享请求类还用于其他券，正式分派拒绝未开放的页签。
- 成功读取 `GachaGetResponse`，`chara_array` 和 `first_flag` 按位置对应。服务端在同一事务校验名单、余额和空间，更新已用次数或扣点，写入库存和抽取凭据。保留已有请求编号的重放行为。原客户端不带独立抽取编号，未带编号的再次点击和断线重发不能区分。
- `MyPageGachaTop` 两处调用 `IsStockCharaOverLitleTooMuch`，0x731710–0x731728 判断当前持有达到容量加 50。服务端在展示次数和实际扣款前均复核该阈值，沿用黑卷的抽前计数。

## 资料和项目规则

[新服抽取联测](../tests/test_friend_draw_live.py) 在同一隔离存档使用初始名单，按 `TicketGachaBase.GetCommunicaParam` 第 43–47 行和[黑卷编号](GUIDE_030.md#075078-黑卷抽取)提交 999997，核对十张黑卷的扣除和逐张首次获得标记。再按 `FriendGacha.GetCommunicaParam` 读取面板的 `numExec`，分别验证首免、消耗 100 友情点、余额不足和跨 UTC 日再次免费。首页和两版抽取面板均重读同一余额。十张黑卷与 100 点是隔离测试前置余额，不是创档奖励。

[2013 年 2 月版更新介绍](https://app.famitsu.com/20130219_131331/)记载友情抽取消耗 100 点，并支持默认十连。[五属性武将图鉴](https://app.famitsu.com/20130311_138354/)给出茶々、風魔忍者、救世済民・顕如和五代目風魔小太郎的编号、星级、属性、能力与必杀。新库武将 13、17、16、20 按图鉴和项目 `character_sources.json` 中 FC2「武将No.001～060」核对，觉醒技能采用 FC2 独立槽位。

沿用[小动物指南 0.30 的项目约定](GUIDE_030.md)，友情单抽 100 点，十连 1000 点，默认每日一抽免费，按 UTC 日重置。管理员可调整每日免费次数。可免费时面板优先单抽，付费十连不占免费次数。余额不足返回业务码 2002。未查到 6.3.0 原服完整概率和重置时区。

正式启动首次创建卡池时，友情 1、5、9、13、17 初始等权并开放。整池必须具备可用定义且星级匹配。服务重启、手动清空、编辑或删除均不补写，既有凭据不变。单独导入候选不会打开开关。其他券抽及首领的条件见[商店与抽取](SHOP_LIVE.md)。

黑卷 078 的六人候选尚缺濃姫。资料指向模型 871、图鉴 859，现有种子图鉴 859 被模型 1001 占用，871 处于 804。1001 配对形态缺乏可确认的独立编号。保留这两个位置，新库仅开放已核对的六星武将 4、8、12、16、20，消费教程的道具 22。

## 验收

[签名测试](../tests/test_friend_draw_live.py)使用临时 MySQL 和正式启动入口，覆盖新库与二次启动、免费单抽竞争、十连、关池后重放、持有上限和黑卷手动配置。另由普通合战 2001 结算，确认助战可使预置的 90 点增加到 100 点，抽取后 006 显示 0 点。首关掉落的武将 21 用作强化素材，初选武将升级后队伍数据同步变化。
