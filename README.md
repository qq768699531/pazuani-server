# Pazuani Server

服务端发布包只含 `server.py`、`game/` 和 `database/`。资源随包提供，配置、密钥、日志和资源版本记录由运行环境单独保存。配置完成后执行 `python server.py`，默认端口为 80。详见[服务端说明](docs/SERVER.md)。

**后台通过 HTTPS 使用 Directus 数据工作室与游戏管理扩展。** 访客可浏览公开武将图鉴。登录后按角色授予资料编辑或管理权限，玩家数据仅限管理员。公网游戏入口为 HTTPS 443，HTTP 80 以 308 跳转到 443。Directus 管理端和访客图鉴使用 HTTPS 8080。部署步骤见[管理门户](docs/SERVER.md#管理门户)。

开发目录为 `src/game`、`src/database` 和 `tests`，管理网页源码在 `src/game/admin/directus`。开发机可使用 `start.bat`。

> **当前开放范围**　签名接口仅开放登录、名称初始化、删号申请与撤销、按定义库创建存档、核验存档初始化状态、读取新手教程战斗、已有存档与已核对的数据查询、后台配置的首领召唤和按月登录奖励。其他新手发放、其他抽卡、其他战斗及结算等未核实入口已关闭。后台仍可维护资料。下文涉及关闭入口的内容仅记录历史实现，实际开放清单见 `src/game/signed_dispatch.py`。

管理后台可新增、编辑和删除卡池，每个卡池直接维护成员和权重。详见[常驻名单与指南核对](docs/GUIDE_030.md)。其他内容的新增、复制、批量补齐和删除仍由后台之外的开发流程处理。好友关系、剧情前置条件只读。

[武将资料来源、配置补丁与未核实字段](docs/CHARACTER_RESEARCH.md) · [FC2 图鉴、觉醒与进化路线导入](docs/FC2.md)

独立游戏服务，提供新闻、资源及游戏客户端接口。

离线研究资料、增量索引、抓取缓存和导出表统一放在同级项目的 `../pazuani-decompile/research/`。服务启动和打包无需此目录。

以下目录均由 Git 忽略。不要将这些目录整组上传。

- `runtime/` 存放服务配置、密钥、数据库、资源清单、资源和运行日志。启动与资源加载路径见 `src/game/launcher.py` 和 `src/game/resource_catalog.py`。
- `artifacts/` 存放客户端构建产物、调试签名材料、测试截图和离线备份。请勿公开或部署此目录。

后台武将编辑固定提供 1 至 7 星。项目规则沿用一星 ID 0，二至七星使用同数值 ID。二、三星的原版映射尚未确认，读取时补齐，不改写已有星级表。卡池按星数显示和筛选。

武将编队 Cost 由客户端 `UICommonCharaList.CharaDataChara.GetCost()` 的重写方法（RVA `0x753F68`）读取 `CharacterParamResponse.cost`（偏移 `0x2C`）。原版定价表尚未确认。项目规则将 v8 定义库中的 `cost = 100` 视为占位值，按 `star_level × 4` 返回独立的 `param.cost`，五名五星武将合计 100。其余配置值直接使用。默认星级 ID 0 对应一星，Cost 为 4。该规则不改变 `rarity_id`、觉醒费用 `awake_param.cost` 或历史库存记录。


服务启动、依赖与运行配置见 [服务操作说明](docs/SERVER.md)；服务接口和客户端职责见 [架构说明](docs/ARCHITECTURE.md)。服务运行数据、密钥和可选资源不包含在仓库中。

服务代码迁移自 `qq768699531/pazuani` 的提交 `ed0614c80f9a10fef90f1ee0ded92a63580840e5`。
