# 武将升级与素材经验的原版记录

详情图的「次のLvまで」表示剩余经验。空进度条也可能有少量进度，中途截图不等于完整的单级需求。不同年份的图只证明各自版本的显示值。

| 原图 | 星级 | 当前等级 | 距下一级 |
| --- | --- | --- | --- |
| [慶次郎](https://truth.bahamut.com.tw/s01/201402/5e153149418b49f0acde3802698b54ca.JPG) | 3 | 1 | 101 |
| [修行中の慶次郎](https://truth.bahamut.com.tw/s01/201402/34ce175ac7da4535b1bac5d2e1fd8456.JPG) | 4 | 1 | 101 |
| [前田慶次](https://truth.bahamut.com.tw/s01/201402/0db9ffb6372e22a192d3c0e832caa716.JPG) | 5 | 1 | 201 |
| [炎槍・前田慶次](https://truth.bahamut.com.tw/s01/201402/1f7b1b5e7f017a8acb043df5d7d91a30.JPG) | 6 | 1 | 201 |
| [ジョカ・魔](https://truth.bahamut.com.tw/s01/201605/0cbda2f721a5614281474bda9de6b9fa.PNG) | 7 | 1 | 201 |
| [旋風千人隊長](https://truth.bahamut.com.tw/s01/201601/8603fbca2a0d4a59499b9e2274ad101f.PNG) | 4 | 8 | 220 |
| [金ねこ](https://truth.bahamut.com.tw/s01/201309/88c0c1804ebfcb6d403848ce6294399b.PNG) | 5 | 10 | 270 |
| [津軽為信](https://truth.bahamut.com.tw/s01/201704/27fd87462f781dd6ce0a8c7175d4d184.PNG) | 5 | 3 | 320 |
| [聖人・野見宿禰](https://truth.bahamut.com.tw/s01/201804/2f3533750add5356b0fa06909e1da1fc.PNG)、[No.4044](https://truth.bahamut.com.tw/s01/201809/1071f78b943f2e346916ba0ee20dfb26.PNG) | 5 | 30 | 1,220 |

[天草四郎](https://truth.bahamut.com.tw/s01/201310/1221a2ac0df0f6cef20ad0ec73ac40f8.PNG) 等级 45，剩余 205，经验条约九成。完整一级约两千为图像估计，不能由此确定后续每级的需求。

[法米通猫大出没报道转录](FAMITSU.md#L71)给出银猫约 3,000、金猫约 9,000，同属性加成 1.5 倍。6.30 ARM64 的 Rarity.CalcPowerUpExp（0x6D6C70）读取素材累计经验、倍率和基础值，CharacterLvupResponse.getExp（0x6D6CD0）按稀有度查经验表。未取得原服下发的完整经验表、普通武将基础经验或累计经验继承率。
