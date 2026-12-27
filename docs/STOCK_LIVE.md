# Android 6.3.0 武将库存和进化素材

## 客户端和存档

- 只读核对 6.3.0 的 `INetReqCharaSell`、`CharaSellResponse`（dump.cs 第 72025 行附近）、`MyPageCharaSell` 的选择与回包处理。出售提交序列化的 `chara_list`，每份按武将 ID 和序号定位。响应的 `ryo`、`anitama` 是本批所得，`new_ryo`、`new_anitama` 为到账余额。使用实例的 `em_money`、`anitama`，没有另设按等级推算的价格。
- `MyPageCharaStorageRoom` 第 318–339、573–586 行和 dump.cs 第 66326、66358、66386 行附近分别对应选择、存放、取回。存放与出售按 `chara_id`、`serial_no` 读取，取回同时核对客户端传入的 `uid`。保留原拼写 `request_return_chara_wating_room`。主页持有上限取玩家当前扩容值，待机室上限 100 沿用项目规则，未找到原服上限的可靠资料。
- 存放、取回和出售在同一玩家写事务内校验存档、位置、重复实例和容量，再整批写入。已编队及初始武将不能存放或出售，收藏或已加护武将不能出售。消耗最后一份后保留图鉴发现记录。保护条件是项目防误操作规则。

## 普通战可获得的素材

[官方问答](https://www.racjin.co.jp/pazani/help/c.html)说明合战获得进化素材及不同属性的获取方式。[法米通评测](https://app.famitsu.com/20130213_128457/)和[已核对的 FC2 资料](FC2.md)用于确认满级进化和素材名称。具体配方见[养成](GROWTH_LIVE.md)，获得途径见[普通合战](NORMAL_CAMPAIGN.md)和[掉落](BATTLE_DROPS.md)。

6.3.0 的素材图集按每组八个图标排列，炎、嵐、氷分别使用 5–12、13–20、21–28。取丸薬、枝、般若仮面、家紋、魂、印籠、神酒，跳过各组第三个树形图标。图标位置只作显示索引。新库初始化写入[21 个素材定义](../src/database/evolution_materials.py)，项目编号为 1001–1007、1011–1017、1021–1027。编号、分类 1–3 和每份卖价 1 两、0 魂玉是本轮暂定规则，原服数值未确认。没有补写旧库，也不会在启动时恢复运营者删除的定义。

## 验收

[库存请求测试](../tests/test_stock_live.py)覆盖存取、满仓、批次回滚、出售和并发。[合战到强化](../tests/test_campaign_inventory.py)核对普通战掉落被消耗后，持有和发现两个标记分别变化。
