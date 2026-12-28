# 探索与双六入口的收件数

查阅了[原版帮助页](https://www.racjin.co.jp/pazani/help/c.html)，未找到首页角标或首进地图的接口说明。以下依据项目提供的 Android 6.3.0 客户端及隔离存档的签名请求。

## 首页角标

`dump.cs` 第 72861–72873 行的 MyPageCampaignResponse 中，`sugoroku_present_num` 位于 0x20，`quest_present_num` 位于 0x24。MyPageCockpit_methods.txt 第 855–860 行、1267–1277 行分别在初始化及刷新时读取两项。ARM64 的 0x5C1300–0x5C1314 分别调用 SetActiveSugorokuDisp 和 SetActiveQuestDisp。0x5C1604–0x5C1614 在探索收件数大于零时调用 SetActiveQuestNum。

服务端在首页快照中分别统计两个活动未领取的礼物，空箱也返回整数 0。与活动内收件箱使用同一查询。查看首页不会领取或删除礼物。[签名回归](../tests/test_board_home.py)从两名玩家互加好友开始，验证两种赠礼分别入账后收件人的两个角标、发件人的空箱和分次领取后的变化。

## 三个独立入口

原包 0x5C913C–0x5C914C 从 MyPageResponse 的 0x50、0x64、0x68 读取 `insessionAwakeEvent`、`sugoroku_id`、`quest_id`，分别传给 MyPageCockpit.AdjustMenu（0x5C4980）。MyPageArmyStart 在 0x543EB4–0x543ED8 按觉醒活动值是否为 2 选择特殊开战请求。以下开关依据项目关卡的实际依赖，未查到原服活动排期。

- 教程中三个入口都关闭。普通觉醒需要武将 21。领取普通奖励后，特殊觉醒检查自己的 25、29。双六的第一波和第二波分别需要 21、29。
- 探索首页与 `quest_init` 共用只读检查。达到换图目标且没有待结算探索战时检查下一图，其余检查当前图。首页只预览，只有初始化成功才切图和结转步数。缺少目标地图、主将立绘、该图遇敌武将、尚未击败的守卫或其固定掉落时，首页关闭探索，直接初始化返回业务错误。导入的地图没有内置遭遇和固定掉落，不套用内置关卡的武将名单。
- [签名回归](../tests/test_board_home.py)覆盖从铜钥匙地图到银钥匙地图时分别缺少冰属性武将和掉落武将，恢复后移除首图武将，确认新图仍能进入。另测守卫素材图标不支持时只关闭探索。

## 与首次建图的关系

上面两项用于角标。原包在 MyPageQuestInit 收到初始化回复后才用 `map_id` 启动地图加载。当前 ARM64 包在 0x707078 的 IsLoadServerData 固定返回 true，0x70BC94 调用 RequestLoadQuestMap，0x738198 将地图号与 0x08000000 组合成资源编号。没有发现通过首页角标或助战人数预先初始化静态网格的路径。参见[首进回包核对](QUEST_CONTRACT.md)。
