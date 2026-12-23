# Pazuani Server

Windows 部署时先安装 backend/requirements.txt，再运行 start.bat configure 和 start.bat check。直接运行 start.bat 即可启动，Ctrl+C 停止。

后端包含 game 和 database 两个顶层 Python 包，管理后台为 game.admin 子包。游戏与管理接口共用 HTTP 端口（默认 80），管理路径为 /admin/。后端直接连接 MySQL 8。部署包不包含凭据。打包、配置和启动见 [部署说明](backend/SERVER.md)。


> **当前开放范围**　签名接口仅开放登录、名称初始化、删号申请与撤销、按定义库创建存档、核验存档初始化状态、读取新手教程战斗、已有存档与已核对的数据查询、后台配置的首领召唤和按月登录奖励。其他新手发放、其他抽卡、其他战斗及结算等未核实入口已关闭。后台仍可维护资料。下文涉及关闭入口的内容仅记录历史实现，实际开放清单见 `backend/game/signed_dispatch.py`。

管理后台可新增、编辑和删除卡池，每个卡池直接维护成员和权重。详见[常驻名单与指南核对](docs/GUIDE_030.md)。其他内容的新增、复制、批量补齐和删除仍由后台之外的开发流程处理。好友关系、剧情前置条件只读。

[武将资料来源、配置补丁与未核实字段](docs/CHARACTER_RESEARCH.md) · [FC2 图鉴、觉醒与进化路线导入](docs/FC2.md)

独立游戏服务，提供新闻、资源及游戏客户端接口。

以下目录均由 Git 忽略。部署时只需要其中的 `runtime/`。

- `runtime/` 存放服务配置、密钥、数据库、资源清单、资源和运行日志。启动与资源加载路径见 `backend/game/launcher.py` 和 `backend/game/resource_catalog.py`。
- `research/` 存放离线核对资料、增量索引、抓取缓存和导出表。已有的 `runtime/character-audit` 和 `runtime/x-research` 可原名移到此处复用。
- `artifacts/` 存放客户端构建产物、调试签名材料、测试截图和离线备份。请勿公开或部署此目录。

后台武将编辑固定提供 1 至 7 星。项目规则沿用一星 ID 0，二至七星使用同数值 ID。二、三星的原版映射尚未确认，读取时补齐，不改写已有星级表。卡池按星数显示和筛选。

武将编队 Cost 由客户端 `UICommonCharaList.CharaDataChara.GetCost()` 的重写方法（RVA `0x753F68`）读取 `CharacterParamResponse.cost`（偏移 `0x2C`）。原版定价表尚未确认。项目规则将 v8 定义库中的 `cost = 100` 视为占位值，按 `star_level × 4` 返回独立的 `param.cost`，五名五星武将合计 100。其余配置值直接使用。默认星级 ID 0 对应一星，Cost 为 4。该规则不改变 `rarity_id`、觉醒费用 `awake_param.cost` 或历史库存记录。


Windows 启动、依赖与运行配置见 [服务操作说明](backend/SERVER.md)；服务接口和客户端职责见 [架构说明](docs/ARCHITECTURE.md)。服务运行数据、密钥和可选资源不包含在仓库中。

服务代码迁移自 `qq768699531/pazuani` 的提交 `ed0614c80f9a10fef90f1ee0ded92a63580840e5`。
