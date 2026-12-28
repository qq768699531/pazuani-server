# Android 6.3.0 环境、快照与排障

凡影响游戏行为的改动都要实际运行客户端验证。可用模拟器、专用测试机或自动化驱动实际游戏。下列设备和端口来自历史实测，使用前核对当前环境。客户端快照操作已获项目授权。

## 模拟服启动前核对定义

临时 MySQL 初始模板保留资料还原前的名字，不能直接用来验收游戏。连接正式服只读导出武将身份及模型，使用项目连接配置和 mysql --default-character-set=utf8mb4 -NB。把以下查询结果保存为本机 artifacts 下的 UTF-8 TSV，不带表头，不提交。不要取玩家数据、会话或凭据。

```sql
SELECT c.id, c.collection_no, m.model_id, HEX(c.name), c.star_id,
       m.awake_model_id, m.costume_model_id
FROM characters c JOIN character_models m USING(id) ORDER BY c.id;
```

每次启动全新模拟服，在 test_db 生成的隔离 MySQLDatabase 上执行下列步骤。必须在 load_runtime_catalog、load_character_catalog、创建账号和生成战斗之前处理。prepare 先还原仓库资料，再按武将 ID 同步身份表和模型表并回读验证。旧场次缓存着生成时的名称，回退设备快照不会刷新它。

```python
from tests.client_catalog import prepare
from game import gacha, service

print("CATALOG", prepare(db, snapshot_path))
units = service.load_character_catalog(db)
unknown = [k for k in gacha.pool_ids(units) if units[k]["param"]["em_name"].startswith("Character ")]
if unknown:
    raise ValueError(f"Unresolved playable names: {unknown}")
```

记录导出时间、核对行数、修正前的差异及 drift=0。仅资源记录要与公开武将分开统计。数值与技能来自仓库还原流程，未逐项与线上比对时不能声称全库同步。启动失败先查资料，不能以种子库代替。更换快照后确保账号对应当前隔离档。

使用[同步工具](../../../../tests/client_catalog.py)时，`db` 必须来自当前进程的 `tests.mysql_instance.test_db`，`snapshot_path` 指向七列文件。导出与回归分开执行，测试程序只读本地文件，不接生产数据库。正式资料变更或无法确认快照时效时重新导出。同一轮可复用同一份已核对的快照。行数、名称和差异统计随版本变化，不把往次数字写成验收阈值。

发现 `Character 数字` 时，分别核对截图对应的场次、生成时的武将 ID、隔离库身份和模型、快照及加载后的 `param.em_name`。从截图上的数字不能推断图鉴号。历史案例见[强敌和妖魔复验](../../../../docs/CHALLENGE_BATTLES.md#本阵强敌入口及难度编号)。

## 从连接到重放

1. **隔离存档。** 在仓库根目录设置 `$env:PYTHONPATH="src;."`。用 `tests/mysql_instance.py` 的临时 MySQL 8、独立数据目录、`tests/isolated_server.py` 的回环端点和 `game.launcher._serve`。核对游戏版本、资源目录、协议配置。需要跳过教学时仅在隔离档准备初始武将和教学完成状态，报告时标明起点。不要拿正式服玩家测试。
2. **核对包和设备。** 本机曾用 `D:/Android/Sdk`、`Small_Phone`、包名 `jp.mbga.a12010716.lite`、启动组件 `.KunitoriActivity`。需要快照时使用独立、可写的测试 AVD，避免沿用历史临时启动参数 `-read-only -no-snapshot`。先用 `adb devices` 和 `adb -s $serial shell pm path $package` 定位，比较设备 APK 与本地测试包的 SHA-256。曾用 `artifacts/client/MobageSDK-startup-fix.apk`，不能据此声称原封 APK 已通过。不要修改 APK 来掩盖服务端错误。
3. **检查连接。** 从 `tools/mobage/MobageBridge.java` 确认桥接地址。本轮设备端和宿主机端口均为 53164。确认宿主机可访问版本接口，再执行 `adb -s $serial reverse tcp:53164 tcp:53164` 和 `adb -s $serial reverse --list`。监听进程存在但宿主机仍连不上时先查沙箱网络隔离，必要时申请在宿主机回环地址启动测试服。不要对外开放测试端口。
4. **定位卡住的位置。** ADB 命令挂起时先查设备状态和进程，必要时用 SDK 自带的 adb 另开空闲服务端口。服务端口用 `-P` 指定，设备用 `-s` 指定。切换连接后重新确认反向转发。不要重启其他设备或终止共享 ADB 服务。
5. **记录证据。** 以当前截图定位点击和滑动位置。记录操作前后截图、服务端 HTTP 路径和业务码，必要时在隔离服只记录目标玩法字段。排除令牌、签名、密钥及个人资料。用同次操作的时间顺序关联界面和日志。等待画面或请求完成再操作，不用连续点击探路。
6. **修复并复验。** 将失败请求和上游状态写入签名测试，看到失败后再改实现。重新加载修正后的服务端，核对实际运行版本，重走失败路径及返回页面。结束后停止本次的模拟器、专用连接、临时服和数据库。截图和日志放在本地 artifacts，长期结论写入专题。

## 异常定位

网站地址和端点地址均可在客户端修改，包括写死在 APK 内的地址。逐项核对 WebView 链接、游戏接口与资源请求的实际目标。保留原包，另存改址包，按环境记录脱敏后的新旧主机、端口、路径及包摘要。不要全局替换无关域名。保留查询参数、原有调用顺序和安全校验。复验时从游戏内原按钮发起，核对目标服务日志、状态码及最终画面，分别报告原包与改址包的结果。

| 现象 | 优先检查 | 继续条件 |
| --- | --- | --- |
| 快照恢复后设备 offline | 用序列号查设备、系统启动状态和转发。若同一快照持续离线，保留快照，仅冷启动该专用 AVD | 核实包摘要、账号与端口后再恢复操作。不要重启共享 ADB |
| 启动时报 HTTP 400 | 对照桥接目标、ADB 反向转发、实际监听端口和服务端允许的 Host | 请求已进入预期处理器。不要放宽主机检查或先清档 |
| 网页白屏 | 从测试应用日志只取 WebView 主机、路径及错误码，对照本服 GET。区分旧域名、TLS、路由、鉴权、正文和渲染 | 游戏内按钮实际展示才算走通。浏览器直连仅证明该主机上的页面可用。不要记录带令牌的完整 URL |
| 动画停在零奖励或识图不匹配 | 等稳定帧，再看业务码、库存和余额。若仍不符，保留原图和请求序列 | 查清前一次操作是否提交后再决定是否重试。不要盲点第二次 |

复测同一问题要有新的依据，例如已加载修复代码、核对过不同入口或换用了匹配的快照。首次白屏、错误域名和服务端业务拒绝分别记录。

## 保存与回退模拟器快照

在登录完成、进入活动前、选择助战前或结算分支前保存稳定画面。等请求完成、事务提交且动画结束。用新名称保留不同分支，避免覆盖原有快照。记录 AVD、系统镜像、客户端版本、资源版本、隔离账号、服务器版本、存档基线、步骤与预期余额。快照可能包含登录状态，保留在本地测试环境。

通过 Android Emulator 的 Snapshots 面板保存和加载，或使用以下 PowerShell 命令。先从设备列表确认目标，将示例序列号和名称换成本次值。保存后检查列表，首次使用时试恢复并核对界面。

```powershell
adb devices
$serial = "emulator-5568"
$point = "survival_before_start_01"
adb -s $serial emu avd snapshot list
adb -s $serial emu avd snapshot save $point
adb -s $serial emu avd snapshot list
```

需要回退时先保存本轮证据和仍需保留的设备状态，按下表准备隔离服，再恢复。恢复会覆盖设备当前状态。恢复后核对 ADB 连接、端口转发、游戏登录态、余额和进行中的场次，确认后再操作。

```powershell
adb -s $serial emu avd snapshot load $point
adb -s $serial get-state
adb -s $serial reverse --list
```

| 验证目标 | 服务端如何配合 |
| --- | --- |
| 同一起点比较修复前后，或分别测试撤退和全通 | 模拟器快照不包含外部 MySQL。先隔离请求，重建与快照匹配的测试存档、场次及余额，再接通。无法复原会话或返回键时，从更早的入口重新登录走流程 |
| 断线后重发、奖励仅发一次 | 保持服务端首次提交的收据和余额，只回退测试设备。确认客户端实际发起了重试，再核对发放次数 |
| 首次进入、资源预加载、冷启动 | 从对应的未加载状态启动。已预热的快照不能证明首进成功。需要全新安装时使用独立的新测试环境 |
| 并发与过期 | 用独立测试账号和隔离服务端控制时序。恢复设备不会倒退服务器时钟。用客户端检查最终可见结果 |

设备配置、系统镜像或模拟器版本变化可能让快照失效，软件渲染也可能影响可靠性。恢复失败时从干净测试环境重建起点。参见 [Android 快照说明](https://developer.android.com/studio/run/emulator-snapshots) 和 [模拟器控制台](https://developer.android.com/studio/run/emulator-console)。

## 生存战案例

以 [生存战实测记录](../../../../docs/SURVIVAL_EXIT.md) 为准。下列数值来自一次三关课程，不能固定为所有活动参数。

| 观察 | 后续检查 |
| --- | --- |
| 首次确认发 `area_id=-1`，消耗取课程 `em_need_morale` | 与普通合战分别追踪写包分支。续关不再扣士气 |
| 关卡号依次为 63101、63102、63103，战果字符串仍为 `{"area_id":63101}` | 续关更新敌人序列，保留入口编号。按存档进度发奖，不能按上报编号判末关 |
| 末关领奖后先刷新主页等数据，再发战果、任务、周数 | 查队列、战前余额、奖励明细和客户端累加动画。战后还要返回并重读 |
| 逐关直接入账时，1000 加 165 曾显示 1330，返回后为 1165 | 用户指定逐关记录両，全通或主动撤退统一入账。过期后首次读主页或重开补发已过关両。该规则不外推至其他道具 |

回归覆盖完整通关、主动撤退、重复结算、过期前后、已过关重开和未过关重试。区分模拟器亲自走过的路径与只在隔离服务端验证的分支。

## 有部署任务时

按[服务端发布与交接](../../pazuani-server/SKILL.md#发布与交接)执行。保留客户端验收所用版本和数据范围，便于与实际发布内容比较。
