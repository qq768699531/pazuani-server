# 服务架构与兼容边界

启动与安全配置见[服务操作说明](../backend/SERVER.md)。新闻、资源及客户端接口由同一 HTTP 服务提供；数据库保存游戏状态。接口与数据结构以服务代码为准，不将本文作为最终协议契约。

## 后台资源包编辑

“资源包编辑”通过同源 POST `/admin/api/bundle-editor` 使用 `preview_catalog.files`，仅从已登记的本地 UI 和剧情资源读取。原包上限 16 MiB；type-7 输入需要校验通过的预览元数据并按包装偏移还原完整 UnityFS。服务启动时预热常驻受限子进程（512 MiB 内存限制、单请求 20 秒超时），不预解码具体资源包；纯后端入口 `admin.bundle_editor.parse_bundle`、`read_object`、`package_modified` 复用同一单文件 UnityFS/type-7 校验与回读验证，不依赖 Unity Editor/引擎。当前支持解析 Texture2D/TextAsset/Sprite 对象元数据，读取 UTF-8 TextAsset（≤4 MiB）及受限 Texture2D 为 PNG；打包仅支持基于明确输入包替换单个现有 UTF-8 TextAsset 或同尺寸 PNG（独立内嵌 Texture2D、无 mipmap/Sprite/共享对象、输出 RGBA32），不创建新对象、不支持多对象替换或输出 type-7。替换内容与 PNG 预览各限 4 MiB，JSON 请求限 6 MiB。每次从原包重新生成单项修改并回读校验未修改对象和替换结果，下载普通 UnityFS，不写服务器文件或数据库，未验证原客户端兼容性。`inspect` 与 `preview` 的成功结果按路径、大小及纳秒级修改/变更时间在上限 48 MiB、64 项的服务进程内存缓存中复用，源包或 metadata 变化后自动失效，失败结果不缓存；`export` 不走该结果缓存，仍每次重新读取并校验原包。

管理端武将属性图标通过同源 GET `/admin/api/attribute-icons/{0-4}` 只读返回 PNG，复用必杀图标所需的 `runtime\resource\GameObject\UI_common_2.prefab` 与 `runtime\resource\Texture2D\UI_common_2.png`；按原客户端 `CommonAttribute.GetAttributeIconSpriteName` 核实的映射裁取 `mark_honoo`、`mark_koori`、`mark_arashi`、`mark_sei`、`mark_ma`，不复制素材到仓库，缺素材返回 `atlas_missing`/`atlas_invalid`。

## 后端规则与事务

`backend/account/domain` 处理数值校验与计算、抽取序号分配、资源恢复和钱包余额，不读取时钟、HTTP 或数据库。`account/numeric_rules.py` 负责读取定义库并保留原计算入口。`account/recovery.py` 在写锁内取时并保存结算结果；`account/wallet.py` 复用调用方事务，不自行提交。

管理端修改经验时，`database/admin_player.py` 在同一写事务内检查版本并提供读写接口，`account/admin_progress.py` 协调经验变更、按旧上限结算和保留未编辑资源的计时。其他管理区段仍通过现有数据库模块处理。

## 自建规则与数据安全

- 原版协议兼容功能只适用于受信任的本机环境，不验证 Mobage、账号或会话；不能通过代理暴露。协议共享签名不认证玩家身份，`user_id` 可被冒用。固定测试会话、空 OAuth 占位、设备状态响应，以及教程、抽取、餐厅、邮件、剧情赠礼等测试规则都不是原服务规则。未完成的认证、战斗和养成等不能据此视为可用或 APK 可玩。
- 原客户端没有已确认的抽取幂等标识；未携带自建 `local_request_id` 时重复请求会再次授予角色。餐厅喂食请求也没有幂等标识，重复请求会再次扣款或消耗物品。教程 BP 和首领结算的本地去重只适用于当前单场教程，不能推广到多场战斗。
- 图鉴展示与角色持有是不同概念；未持有角色也显示 `find_flag` 是自建选择，而非已证实的原版发现规则。角色属性可暂定 100，但不是原版数据。角色等级有上限，统帅没有游戏等级上限。
- 角色设置按用户及角色类型保存，自动卖出、自动觉醒和高清默认关闭；现有客户端更新请求只保存前两项，高清尚无对应写入接口。餐厅状态关联教程初始角色的 0 号实例，饱腹率沿用现有餐厅状态；初始选择或实例缺失时拒绝请求。
- signed 请求的 `user_id` 直接作为存档和玩家数据的键，`device_id` 不关联本地账号；同一 `user_id` 不因设备变化而切换存档，不同客户端使用同一 ID 会共享存档。服务端不生成身份，也不替换客户端登录回调。旧数据不迁移。真实显示名的 Mobage 同步提供方尚未实现。
- 账号显示名独立于游戏存档，按 signed `user_id` 保存在用户库 `account_display_names`。`request_update_mobaname.php` 没有名称字段，本地以定义库中的自建初始显示名 `Player` 初始化缺失账号名，已有账号名不覆盖；无存档时只持久化账号名并返回原版空正文，不创建存档，随后创建的新存档优先使用该账号名。已有存档进入首页时，在同一业务写事务内校验已有设置和编队，仅对 NULL 名称复用条件更新并重新读取持久值，提交成功后才返回首页；名称更新请求复用同一补名逻辑，已有名称不覆盖，后续首页不再更新名称行；缺失或无效设置、真实编队错误和存储错误不会被补造或吞掉。此初始化按首页使用触发，不是旧库批量迁移；Mobage 名称同步仍未实现。
- 角色库存仍保存参数快照。旧实例仅缺技能对象时，可在库存身份与完整角色目录一致等条件下读取投影补齐，数据库不改写；身份冲突、空值或类型错误仍拒绝。内置技能为暂定规则，不能视为原版技能，也不能据缺字段推断存档来源或客户端故障原因。

## 原版客户端证据与未知

以下保留迁移说明中对离线客户端声明和静态逻辑的观察；仓库未随附可定位到具体文件或偏移的原始证据，不能将本地测试响应视为原服务证据：

- 版本检查路径为 `GET /~app03/v63000/request_app_version.php`，正文声明整数 `app_version`。传输使用 UTF-8、RC4、Base64 和 HMAC-SHA1；携带数据的请求使用 `data` 表单字段，签名开启时还携带 `signature`，解密响应按签名、响应头、响应正文分行。完整认证和服务行为仍未知。
- 对原版客户端调用链的分析显示，Mobage SDK 的 `PlatformListener.onLoginComplete(userId)` 经 UnityProxy 和 Unity 委托原样传入 `NetworkManager.onLoginComplete`；其 `user_id` 不等同于设备 ID 或自建账号 ID。历史修改 APK 曾固定返回 `"1"`，当前安装包是否如此尚未确认。SDK 与原服务如何创建、持久化该 ID 仍未知。
- 创建存档的 `character_id` 是教程选择编号，不是角色 ID；红、黄、绿按钮分别为 0、2、1。实际角色身份、模型、排序号和剧情映射尚未找到，不能从资源编号猜测。
- 教程重播响应声明 `stockCharaList` 和整数列表 `firstTeamList`；客户端静态逻辑识别角色编号 `-1` 的空槽，并在教程分支加入支援槽。当前单角色编队、波次、棋盘、背景与敌人安排是自建测试数据，尚未完成 APK 验收。
- 客户端声明了主页和战斗等路径，以及 `pp`、`bgno` 等字段，但不足以确定完整请求、认证和响应行为。`request_update_mobaname.php` 只携带会话、用户和设备标识，没有名称；原服务如何取得昵称未知。
- 客户端请求 `GET /~app03/AssetBundles/v63000/Android/Message/MessageTimeStamp.txt?datetime=...` 。服务端优先从 `runtime\resource\Message\MessageTimeStamp.txt` 原字节发布该精确静态路径，已配置资源目录且加载时缺少文件则返回五行 `0`。v63000 的 `MessageManager.SetTimeStampList`（0x541370）按 LF 拆分，`RequestDownLoad`跳过 SYSTEM，读取索引 1 至 4，缺项使用 0。未配置资源目录或登记后文件被删除仍返回 404。
- 物品列表未找到物品时客户端返回数量零；邮件数量声明为整数 `notOpenNum`；BP 响应声明整数 `m_bp_rec_all`，其原版语义未确认。剧情播放的 `event_type` 是播放类型（0 至 3），不是剧情事件编号。
- 存档初始化、昵称更新和战斗任务参数上报的客户端回调不消费业务正文；战斗任务上报包含连击、技能次数、击败敌人数、六种消除数量和整数数组 `defeat_enemy_array`，数组各整数的含义及原版任务规则仍未知。
- 原版令牌响应的 `session_id` 已确认是字符串，实际格式、校验和过期规则未知。

## 外部定义

服务入口可通过显式参数指定定义数据库。角色、技能、规则、教程映射和剧情赠礼定义保存在定义库，玩家状态保存在单独的用户库；数据结构和校验分别以 [角色定义](../backend/account/character_definitions.py)、[教程映射](../backend/account/tutorial_catalog.py) 和 [剧情赠礼](../backend/account/story_gifts.py) 为准；已领取的赠礼配置不得更改。

首次启动使用仓库附带的定义模板初始化 `runtime\definitions.sqlite`，并独立创建 `runtime\users.sqlite`；已存在的数据库不会被模板覆盖。旧 v3 库不自动拆分、迁移或删除，部署须另行规划并保护原有玩家数据与后台编辑。角色以资源 ID 作为本地角色及模型 ID；角色、排序、技能及属性不代表已还原原版。教程暂定红色选择 0→角色 1、绿色选择 1→角色 2、黄色选择 2→角色 3，创建存档只授予所选角色。这是用户授权的自建映射，不是原版映射；缺少所引用角色时拒绝加载，不自动改选。

默认配置为三个选择定义 `(adv_part_id=1, area_id=-1)`，四事件为 TOP/START→1、END/HOME→2。这是用户明确授权的自建规则，允许重复播放，不是还原的原服映射。原客户端静态调用确认初始教程使用此请求键及 START/END；已解事件 1 引用 Tutorial001（战前），事件 2 引用 Tutorial002（战后），调试事件 900001 不参与映射。客户端没有通用的零或负事件 ID 跳过机制，不能用这些值代替未知事件。

播放标记接受该剧情的 `event_type=0至3`，按字符串 `user_id` 保存并去重；教程完成后仍允许读取剧情和记录战后/重播标记，不重新创建待教程状态。其他剧情或播放类型仍拒绝。未定义的剧情/区域返回 503，并记录 `Tutorial story unavailable reason=story_mapping_missing` 及选择、剧情和区域编号，不输出用户标识或密钥。运行资源目录须包含两事件的 `Event\xml\xml_Event_00000{1,2}.assetbundle` 和 `Event\txt\txt_Event_00000{1,2}.assetbundle`；原有资源索引按原字节发布它们，不把解出的文本替换成下载包。后续区域分支与实际 APK 播放仍未验证，不能据接口成功认定完整教程可用。

剧情赠礼没有新增默认定义：现有兼容规则允许 `(adv_part_id=1, event_type=1或2)` 查询空列表，其他未配置请求及不存在的赠礼领取返回 404。
