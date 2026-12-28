# 单机主库与云端恢复

游戏和 Directus 只写本机 MySQL 8 的 `pazuani`。用户指定 RDS 仅用于恢复。此调整位于数据库部署层，原版客户端入口、请求、响应和游戏状态规则均未变更。游戏启动只读本机配置，不执行建表或云端恢复。

## 首次部署

1. 使用独立的本机 MySQL 8，绑定 127.0.0.1，启用行格式 Binlog、sync_binlog=1 和 innodb_flush_log_at_trx_commit=1。准备同字符集、排序规则的空库。本机游戏账号和同步账号分开。游戏和 Directus 通过 systemd 的 After 和 Wants 依赖 mysql.service，不依赖同步服务。
2. 创建无登录权限的 pazmirror 系统用户。安装 [同步脚本](../tools/mysql_mirror.py) 至 `/usr/local/lib/pazmirror.py`，使用项目的 PyMySQL 依赖。安装 [systemd 单元](../tools/pazuani-mirror.service) 到 /etc/systemd/system。将 /var/lib/pazmirror 及其子目录设为仅 pazmirror 可访问，目录 0700，凭据 0600。
3. 在 source 和 cloud 子目录分别存放 mysql.json（host、user、可选 port）与 mysql-password.txt。source 使用 127.0.0.1，cloud 另放 mysql-ca.pem，校验证书链及主机名。云端账号需读取结构、查询和写入目标行。首次克隆本机账号需要建表、引用、读写和全局 REPLICATION CLIENT 权限。确认源库仅有 InnoDB 基表、显式主键，无触发器、事件和存储程序。禁止其他进程写入目标副本。
4. 以下命令在服务器 Bash 中执行。先做 clone，允许原服务继续写 RDS。停止原服务和所有其他写入后再执行 finalize。它仅允许对未被修改的暂存副本补齐一次云端变更。验证失败时保留现场，禁止启动新写入端。

```bash
mirror() {
  runuser -u pazmirror -- /srv/pazuani/venv/bin/python -B /usr/local/lib/pazmirror.py "$1" /var/lib/pazmirror
}
mirror clone
# 停止原有写入端，确认没有其他写入
mirror finalize
mirror verify
```

5. 将同步账号在本机收窄为 SELECT 和全局 REPLICATION CLIENT。游戏与 Directus 改用回环地址、独立于同步服务的应用凭据。执行 `systemctl daemon-reload` 与 `systemctl enable --now pazuani-mirror`，启动游戏和 Directus。普通重启无需再执行 clone 或 finalize。

## 维护窗口变更表结构

仅在已完成首次部署、同步方向未变时使用。停止游戏、Directus、同步服务和两端其他写入。复用上文的 `mirror` 函数，先执行 `mirror sync` 和 `mirror verify` 确认旧基线一致。对本机和 RDS 完成同一批 DDL 与数据变更，分别核对业务数据及预期表清单。保持停写，按顺序执行以下命令。

```bash
set -e
mirror rebaseline
mirror verify
systemctl start pazuani-mirror
```

`rebaseline` 只读两端数据库，使用同步服务的同一把锁。它要求已有正式 state.json、无待确认提交、本机 UUID 未变、表结构非空且相同、全量行摘要相同，并再次确认本机 Binlog 位点在核对期间未移动。全部通过才原子替换本机状态文件。它无法发现两端同时发生的同一误删，不能替代业务核验或备份。任一步失败应保持停写，检查差异与位点，禁止删除或手改状态文件。确认同步服务正常后再启动写入端。`run`、`sync` 和 `verify` 均不会自动重建基线。

## 运行和核验

每轮完成后等待 5 秒。Binlog 位点未动时不连接云端。位点改变时读取本地全库一致性快照，按表摘要筛选，在 RDS 读取变化表并按主键比较。一个事务内删除消失或被替换的行、插入新值、核对所有受影响表，再提交并保存进度。生成列由数据库计算。该方式复制最新行状态，不逐条重放历史事件，也不复制仅自增计数器的变化。全库扫描成本随数据量增长，需要监控负载。

通过 `journalctl -u pazuani-mirror` 查看提交、错误与重试。云端不可达时 systemd 在进程退出 15 秒后重试。state.json 记录上次成功位点、表摘要和待确认的提交。不得删除或手改。发现受影响表的云端内容偏离历史记录时停止发布，检查其他写入来源。DDL 变化会阻止同步，结构变更需安排维护窗口重新建立一致基线。定期执行全量核验以发现冷表偏差。

```bash
set -e
trap 'systemctl start pazuani-mirror' EXIT
systemctl stop pazuani-mirror
mirror sync
mirror verify
```

严格核验时应暂停写入。发生故障时隔离旧主库及其同步进程，确认云端副本的最后成功时间，在新主机按首次部署流程恢复。新主库有写入后禁止直接切回旧副本。异步同步存在未上传的丢失窗口，误删也会传播。应另行启用并核验 RDS 独立备份和时间点恢复。数据库副本仅含文件元数据，Directus uploads、游戏资源、服务密钥和配置需单独备份。
