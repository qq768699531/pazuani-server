# Pazuani Server

服务端发布包包含 `server.py`、`game/`、`database/` 和 `tools/`。资源随包提供，配置、密钥、日志和资源版本记录由运行环境单独保存。配置完成后执行 `python server.py`，默认端口为 80。详见[服务端说明](docs/SERVER.md)。

**后台通过 HTTPS 使用 Directus 数据工作室与游戏管理扩展。** 访客可浏览公开武将图鉴。登录后按角色授予资料编辑或管理权限，玩家数据仅限管理员。公网游戏入口为 HTTPS 443，HTTP 80 以 308 跳转到 443。Directus 管理端和访客图鉴使用 HTTPS 8080。部署步骤见[管理门户](docs/SERVER.md#管理门户)。

开发目录为 `src/game`、`src/database` 和 `tests`，管理网页源码在 `src/game/admin/directus`。本地测试用 [start.bat](start.bat)，正式发布用 [publish.bat](publish.bat)。

[Android 6.3.0 接口](docs/V63000_ROUTES.md) · [架构说明](docs/ARCHITECTURE.md) · [武将资料来源、配置补丁与未核实字段](docs/CHARACTER_RESEARCH.md) · [FC2 图鉴、觉醒与进化路线导入](docs/FC2.md)

后台武将编辑固定提供 1 至 7 星。项目规则沿用一星 ID 0，二至七星使用同数值 ID。二、三星的原版映射尚未确认，读取时补齐，不改写已有星级表。卡池按星数显示和筛选。

武将编队 Cost 由客户端 `UICommonCharaList.CharaDataChara.GetCost()`（RVA `0x753F68`）读取 `CharacterParamResponse.cost`（偏移 `0x2C`）。服务端按定义中的 `param.cost` 核对编队和进化后的队伍费用。该值与 `rarity_id`、觉醒费用 `awake_param.cost` 独立。原版完整定价表尚未确认。

服务代码迁移自 `qq768699531/pazuani` 的提交 `ed0614c80f9a10fef90f1ee0ded92a63580840e5`。
