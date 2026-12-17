# Pazuani Server

独立游戏服务，提供新闻、资源及游戏客户端接口。

首次检出和每次更新后，先在 `frontend` 目录依次运行 `npm ci` 和 `npm run build`，再部署。Git 不包含生成的 `backend\admin\dist`。

Windows 启动、依赖与运行配置见 [服务操作说明](backend/SERVER.md)；服务接口和客户端职责见 [架构说明](docs/ARCHITECTURE.md)。服务运行数据、密钥和可选资源不包含在仓库中。

服务代码迁移自 `qq768699531/pazuani` 的提交 `ed0614c80f9a10fef90f1ee0ded92a63580840e5`。
