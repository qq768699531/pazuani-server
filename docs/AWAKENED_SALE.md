# 觉醒武将的出售所得

[法米通的觉醒介绍](https://app.famitsu.com/20130419_154266/)记载同形态武将可用于觉醒。未检索到 6.3.0 时期列明售价的攻略。以下公式取自原包，具体价格来自项目武将定义。

## Android 6.3.0

1. `MyPageCharaSell_methods.txt` 第 373–376 行分别调用 CalcSellMoney 和 CalcSellAnitama。ARM64 0x752314–0x752330 读取 StockChara.param 和 awake_param，将 `param.anitama_awake` 乘以 `awake_param.lv`，再加 `param.anitama`。0x752334–0x75233C 按武将编号查出售活动，然后累加该武将所得。当前首页的 `cam_anitama` 为空，未应用额外倍率。
2. `INetReqCharaSell_methods.txt` 第 9、25 行向 request_stock_sell 发送 chara_list，`MyPageCharaSell_methods.txt` 第 457 行读取 new_anitama。服务端根据存档里每个实例的觉醒等级结算。自动出售沿用同一函数。
3. 両的预览另有公式。0x752154–0x752198 使用 Rarity.em_sell、普通等级、SellList.m_baseRate 和 AwakeParam.sell。项目尚无已确认的分星级售价表，両沿用现有项目定价。

## 验证

[签名接口用例](../tests/test_awakened_sale.py)在新档通关普通合战 2001 四次，以两名副本觉醒第一名。按项目配置，觉醒 +2 与未觉醒的两名武将分别值 300、100 あに玉。修复前批量出售只发 200，修复后回执和兑换页余额均增加 400，重放请求不再发放。
