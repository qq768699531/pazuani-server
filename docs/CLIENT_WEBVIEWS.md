# Android 6.3.0 网页和地址核对

以用户提供的 base.apk 内 global-metadata.dat 为基准。工具按输入 APK 的 SHA-256 识别原包及既有隔离桥接包。原包 225 条游戏网址包括 183 条 v63000 请求、41 条 HTML 模板和 1 条 AssetBundles 前缀。183 条中有 180 条匹配签名白名单，另有版本及临时凭据两个 GET。旧教程 [request_stock_add](SECONDARY_LIVE.md) 保持关闭。地址核对不代表功能全部开放。

## 构建与核验

从仓库根目录执行 `python tools/client_urls.py 输入.apk 输出.apk --tools Android构建工具目录`。输出为 zipalign 后的未签名副本，另用 apksigner 签名并验证。签名后对输入 ZipFile 与输出 Path 再调用 `tools.client_urls.verify`。签名、构建产物和私钥不进仓库。不同签名不可直接覆盖安装。

只将 `https://www.pazuani.net/` 等长替换为 `https://223.254.150.120/`，保留路径、格式参数、第三方 SDK、逻辑和资源。原包元数据共 454 处，桥接包剩余 77 处对应 40 条网页。既有桥接包内 185 条回环地址仍仅供隔离测试。禁止将桥接登录当作生产认证。验证包不证明第三方登录或 WebView 渲染成功。

## 个人试玩版直连

本节仅适用于用户批准的个人试玩包。原包只替换网址后，原 Mobage 登录仍显示停服公告。使用既有启动桥接后，裸 IP 的 HTTPS 在 Unity 2021.3.38f1 实测报 Curl error 60，UnityTls error code 7。ADB 转发的 HTTP 和 Android WebView 的 HTTPS 均不能证明 Unity 能验证 IP 证书。

个人版使用 `https://223-254-150-120.sslip.io`，依赖第三方 DNS。游戏、资源、网页和桥接登录均使用该域名。基于已验证桥接包保留现有 SDK 与玩法，只改地址和相关字符串长度、索引、签名。与原包核对游戏网址，公告恢复原路径 topics.php。签名后核对所有 ZIP 成员、地址、DEX 反汇编与证书。原有等长域名工具不适用于此变长地址。产物、测试脚本与签名资料均不提交。仅供个人试玩，安装绑定的身份不能视为生产认证，不用于支付。

直连验收前检查 adb reverse 列表为空。PazuA 隔离复验时，同版本覆盖安装后，应用目录 files/il2cpp/Metadata/global-metadata.dat 仍是旧版。用 adb shell pm path 对照 APK 哈希，再取日志 SERVER_ADDR、URL 的来源和这份缓存的 SHA-256。日志不要记录查询串。先保存专用模拟器快照，在全新隔离安装核实各 WebView 指向本服。不要让玩家删除存档或卸载。个人版和本次地图修复版元数据逐字节相同，改动位于地图创建的资源等待处。见 [HTTPS 部署](SERVER.md#个人试玩入口)。

## 抽取与福袋

MyPageGachaTop、MyPageGachaTask 和 MyPageShopLuckyBag 调用的 18 个页面由 [draws.py](../src/game/news/draws.py) 读取定义。仅接受原有路径。查询签名、用户编号和组编号不参与个人库存操作，多个开放阶梯组按编号分别列出。未开池不公布名单。常规比例仅计算有效候选，稀有十连和阶梯额外展示条件保底池。福袋详情取发放清单。活动说明使用「現行サーバーのご案内」，不冒充原公告。PazuA 从游戏内验证 A93stepweb、A93toughinfo、A93friendinfo、A93wonderweb、A93blackweb、A93silverinfo、A93goldweb、A93sengokupage 和 A93sen3page。

实测 PazuB 全新安装个人包，无转发，直连正式服。标题 → 初选弁丸 → 建档（正式服修正士气配置后重试）→ 教学首盘 → 消珠击败首敌 → 第二波。安装包 SHA-256 与交付文件一致。证据在 artifacts/duo19 的 B81clean、B81go、B81created、B81wave、B81wave2。未以此包验收全部玩法。

## 入口与内容依据

原包 Cpp2IL method_dumps 中 MyPageArmyTop 的 ButtonHelp、ButtonReward 和 forcedWebView，MyPageArmyTopSpecial 的特殊按钮对应 army 五页。MyPageRaidTop 的 urlHelp、排名和两种奖励地址对应 ranking 四页。MyPageQuestTop、MyPageSurvivalTop、MyPageToughEnemyTop、MyPageSugorokuTop 的 CButtonHelp 和 CButtonReward 对应各自说明和奖励。MyPageRestaurantTop 的 CButtonHelp 对应饭屋。按原始大小写匹配 GET，查询参数不参与内容渲染。

[觉醒及双六资料](BOARD_EVENTS.md)、[强敌和生存战](CHALLENGE_BATTLES.md)、[妖魔协战](RAID_COOP.md)和[饭屋](RESTAURANT_HOME.md)提供规则背景。未找到完整原网页。按用户授权用日文编写现服说明。强敌、觉醒、饭屋、探索和讨伐引用业务配置，生存战与客户端接口共用奖励生成函数，双六及生存战从只读快照取道具名。没有经济配置的外部探索地图不显示默认奖励。榜单不列玩家，未开放剧情和名次奖励不编造内容。

运行 tests.test_activity_pages、tests.test_sugoroku_pages、tests.test_news_route 和 tests.test_client_urls。上线后从 HTTPS 检查 18 个活动页面状态、正文与日文标题。服务端验收不能代替游戏内显示验证。

## 游戏内复核

Android 6.3.0 隔离桥接包在 PazuB 中使用测试存档，网页请求走正式 HTTPS。MyPageRaidTop_methods.txt 第 889–910 行和游戏内日志共同确认，左下「ランキング特典」的 button_tokuten 打开 absolute_reward.php，右下「討伐pt報酬」的 button_houshuu 打开 relative_reward.php。网页含义按按钮核对，不能从英文文件名反推。

MyPageCockpit.AdjustMenu 在 0x5C4AEC 优先选择双六，不能依赖底栏进入觉醒。MyPageHomeMenuTop 在 0x59862C 创建 home_button_ky，对应 home_param.btn 的 iNo 3。与强敌的 iNo 5 分开判断，教学结束且 insessionAwakeEvent 取 1 或 2 时显示。用户指定二者按生存战的同一周截止日展示，日期不触发清档、发奖或重置。

本地证据保存在 artifacts/duo19。B29 开头的 PNG 是 720×1280 原始截图。游戏使用隔离存档，武将定义与正式服 7547 行逐行一致。打开说明和奖励时应看到「現行サーバーのご案内」及日文正文，关闭后回到原活动。

| 入口 | 实测截图后缀 |
| --- | --- |
| 本阵菜单 → すごろく → すごろくとは、報酬 | help、reward |
| 本阵 → 強敵戦 → 説明、初級報酬 | th、tr |
| イベント → 生き残り戦 → 説明、中級報酬 | sh、sr |
| 本阵饭屋 → お食事処とは | mh |
| 菜单 → 妖魔討伐戦 → 説明、ランキング確認、ランキング特典、討伐pt報酬 | rh、rank、rankPerks、points |
| 菜单 → クエスト → 助っ人選択 → 戦場へ行く → 问号、探索報酬 | qh、qr |
| 本阵 → 強兵計画 → 説明、覚醒報酬 | armyHome、army、ah、ar |

普通觉醒实测先请求 request_awake_event_reward 再请求 request_awake_event，均为 200。参见 server29.log。当前 forcedWebview 关闭，不改动客户端或强制播放未核实剧情。

特殊觉醒使用已记录普通觉醒领取进度的隔离存档。先请求 request_awake_event_special_reward，再请求 request_awake_event_special，均为 200。见 server30.log，B29specialHelp.png 和 B29specialReward.png。MyPageArmyTopSpecial_methods.txt 第 46–60 行把 text01 原样写入 C_txt_Campaign2。B29special2.png 中金额越过屏幕右边缘，服务端缩短现服提示后 B29short.png 显示完整的「覚醒+1で100両」。领取条件和数值不变。
