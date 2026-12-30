# Pazuani Server

服务端发布包只含 `server.py`、`game/` 和 `database/`。资源随包提供，配置、密钥、日志和资源版本记录由运行环境单独保存。配置完成后执行 `python server.py`，默认端口为 80。详见[服务端说明](docs/SERVER.md)。

**后台通过 HTTPS 使用 Directus 数据工作室与游戏管理扩展。** 访客可浏览公开武将图鉴。登录后按角色授予资料编辑或管理权限，玩家数据仅限管理员。公网游戏入口为 HTTPS 443，HTTP 80 以 308 跳转到 443。Directus 管理端和访客图鉴使用 HTTPS 8080。部署步骤见[管理门户](docs/SERVER.md#管理门户)。

开发目录为 `src/game`、`src/database` 和 `tests`，管理网页源码在 `src/game/admin/directus`。本地测试用 `start.bat`。验收后提交到 `main`，双击 [publish.bat](publish.bat) 发布程序到正式服。`publish.bat --check` 只读预检。详见[发布范围与恢复](docs/SERVER.md#一键发布程序)。

> **游戏端进度**　Android 6.3.0 的 [187 条签名接口中已开放 185 条](docs/V63000_ROUTES.md)。新档完成[四波教程](docs/FIRST_PLAY.md)后，可按顺序推进 [75 话物语](docs/STORY_V63000.md)和[普通合战](docs/NORMAL_CAMPAIGN.md)。随包普通合战有 35 个合战、137 个区域、880 波，排期、数值与掉率包含项目推断。
>
> [探索地图](docs/QUEST_V63000.md)按顺序推进 50 张地图。新版个人试玩 APK 会等待地图资源就绪，可直接选助战进图。旧包才需在助战选择页重选「クエスト」。按[钥匙、守卫、门、钱](docs/QUEST_KEYS.md)顺序通关，队伍可装备[探索技能](docs/QUEST_ABILITIES.md)。双六圈奖从邮件领取，银钥匙可开[狸狩](docs/SILVER_BATTLE.md)，金钥匙可开加护花道。[加护合战](docs/GRACE_ROAD.md)可获得带宝珠的狐狸，用[同卡开槽和宝珠合成](docs/GRACE_LIVE.md)把效果装到武将上。

[合战掉落](docs/BATTLE_DROPS.md)可用于[强化、觉醒和进化](docs/GROWTH_LIVE.md)，武将支持[寄存、取回和出售](docs/STOCK_LIVE.md)。[助战积分](docs/SUPPORT_NOTICE.md)可用于[友情抽取](docs/FRIEND_DRAW_LIVE.md)。首次建库配置[友情、抽取券和指定首领卡池](docs/SHOP_LIVE.md)，不重写运营者的已有配置。

新档还可进行[强化猫合战](docs/CAT_BATTLES.md)、[曜日限定合战](docs/WEEKDAY_BATTLES.md)、[讨伐、强敌、生存与钥匙战](docs/CHALLENGE_BATTLES.md)、[觉醒活动、双六和探索](docs/BOARD_EVENTS.md)，[任务表](docs/SECONDARY_LIVE.md)有签名协议和邮件奖励测试，6.3.0 的本阵隐藏了入口。客户端实测与仅协议覆盖的项目见[验收记录](docs/CLIENT_ACCEPTANCE.md)。原服关卡、活动排期、配方和奖励未全部核实。个人试玩服的商品与抽取订单免费交付，游戏内材料照常消耗，未接入外部支付。

管理后台可新增、编辑和删除卡池，每个卡池直接维护成员和权重。详见[常驻名单与指南核对](docs/GUIDE_030.md)。其他内容的新增、复制、批量补齐和删除仍由后台之外的开发流程处理。好友关系、剧情前置条件只读。

[武将资料来源、配置补丁与未核实字段](docs/CHARACTER_RESEARCH.md) · [FC2 图鉴、觉醒与进化路线导入](docs/FC2.md)

独立游戏服务，提供新闻、资源及游戏客户端接口。

离线研究资料、增量索引、抓取缓存和导出表统一放在同级项目的 `../pazuani-decompile/research/`。服务启动和打包无需此目录。

以下目录均由 Git 忽略。不要将这些目录整组上传。

- `runtime/` 存放服务配置、密钥、数据库、资源清单、资源和运行日志。启动与资源加载路径见 `src/game/launcher.py` 和 `src/game/resource_catalog.py`。
- `artifacts/` 存放客户端构建产物、调试签名材料、测试截图和离线备份。请勿公开或部署此目录。

后台武将编辑固定提供 1 至 7 星。项目规则沿用一星 ID 0，二至七星使用同数值 ID。二、三星的原版映射尚未确认，读取时补齐，不改写已有星级表。卡池按星数显示和筛选。

武将编队 Cost 由客户端 `UICommonCharaList.CharaDataChara.GetCost()`（RVA `0x753F68`）读取 `CharacterParamResponse.cost`（偏移 `0x2C`）。服务端按定义中的 `param.cost` 核对编队和进化后的队伍费用。该值与 `rarity_id`、觉醒费用 `awake_param.cost` 独立。原版完整定价表尚未确认。


服务启动、依赖与运行配置见 [服务操作说明](docs/SERVER.md)；服务接口和客户端职责见 [架构说明](docs/ARCHITECTURE.md)。服务运行数据、密钥和可选资源不包含在仓库中。

服务代码迁移自 `qq768699531/pazuani` 的提交 `ed0614c80f9a10fef90f1ee0ded92a63580840e5`。
