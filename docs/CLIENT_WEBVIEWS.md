# Android 6.3.0 网页和地址核对

以用户提供的 base.apk 内 global-metadata.dat 为基准。工具按输入 APK 的 SHA-256 识别原包及既有隔离桥接包。原包 225 条游戏网址包括 183 条 v63000 请求、41 条 HTML 模板和 1 条 AssetBundles 前缀。183 条中有 172 条匹配签名白名单，另有版本及临时凭据两个 GET。8 条账单请求和旧教程 [request_stock_add](SECONDARY_LIVE.md) 保持关闭。地址核对不代表功能全部开放。

## 构建与核验

从仓库根目录执行 `python tools/client_urls.py 输入.apk 输出.apk --tools Android构建工具目录`。输出为 zipalign 后的未签名副本，另用 apksigner 签名并验证。签名后对输入 ZipFile 与输出 Path 再调用 `tools.client_urls.verify`。签名、构建产物和私钥不进仓库。不同签名不可直接覆盖安装。

只将 `https://www.pazuani.net/` 等长替换为 `https://223.254.150.120/`，保留路径、格式参数、第三方 SDK、逻辑和资源。原包元数据共 454 处，桥接包剩余 77 处对应 40 条网页。既有桥接包内 185 条回环地址仍仅供隔离测试。禁止将桥接登录当作生产认证。验证包不证明第三方登录或 WebView 渲染成功。

## 入口与内容依据

原包 Cpp2IL method_dumps 中 MyPageArmyTop 的 ButtonHelp、ButtonReward 和 forcedWebView，MyPageArmyTopSpecial 的特殊按钮对应 army 五页。MyPageRaidTop 的 urlHelp、排名和两种奖励地址对应 ranking 四页。MyPageQuestTop、MyPageSurvivalTop、MyPageToughEnemyTop、MyPageSugorokuTop 的 CButtonHelp 和 CButtonReward 对应各自说明和奖励。MyPageRestaurantTop 的 CButtonHelp 对应饭屋。按原始大小写匹配 GET，查询参数不参与内容渲染。

[觉醒及双六资料](BOARD_EVENTS.md)、[强敌和生存战](CHALLENGE_BATTLES.md)、[妖魔协战](RAID_COOP.md)和[饭屋](RESTAURANT_HOME.md)提供规则背景。未找到完整原网页。按用户授权用日文编写现服说明。强敌、觉醒、饭屋、探索和讨伐引用业务配置，生存战与客户端接口共用奖励生成函数，双六及生存战从只读快照取道具名。没有经济配置的外部探索地图不显示默认奖励。榜单不列玩家，未开放剧情和名次奖励不编造内容。

运行 tests.test_activity_pages、tests.test_sugoroku_pages、tests.test_news_route 和 tests.test_client_urls。上线后从 HTTPS 检查 18 个活动页面状态、正文与日文标题。服务端验收不能代替游戏内显示验证。
