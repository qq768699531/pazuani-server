# 服务部署

发布包顶层为 `server.py`、`game/`、`database/` 和 `tools/`。游戏和资源共用回环 HTTP 监听器。公网游戏使用 HTTPS 443，管理使用 HTTPS 8080。后端连接 MySQL 8。

## 一键发布程序

本地开发仍用 `start.bat` 和隔离测试库。完成对应回归与客户端验收后提交到本地 `main`，无需推送。双击根目录 `publish.bat` 会直接发布并停留显示结果。在 PowerShell 中可用以下命令。

| 命令 | 动作 |
| --- | --- |
| `.\publish.bat --offline` | 离线从 Git 提交打包，检查 Python 和 JSON |
| `.\publish.bat --check` | 只读核对线上基线、变更清单、三个服务和两个公网入口 |
| `.\publish.bat --apply` | 预检并切换，返回退出码，适合命令行 |

沿用本机 OpenSSH、已核验的主机指纹和 SSH 代理。保留公钥选择文件 `artifacts/pazuani-ssh-10197.pub`。首次基线为已核对的 `7837653`，本地需保留该提交。后续以 `/srv/pazuani/published.json` 的程序摘要为准，允许 CRLF 与 LF 差异。发现线上额外文件、缺失或手工改动时先查明来源。没有变化就退出，不重启。

脚本按 `tools/package_server.py` 的程序清单发布游戏、数据库代码、随包定义、同步工具及 Directus 扩展。正式服原资源通过硬链接复用。禁止就地改写共享资源。测试库、运行配置、密钥、日志、APK 和快照不会上传。依赖变动、库表迁移、资源替换、系统服务安装及 Directus 元数据调整需单独处理。涉及扣费、结算或难度修改时仍须核实受影响场次。脚本对文件名含 battle、raid、campaign、puzzle 或 quest 的变更，在预检和停服后检查 raid_run 与尚未结算的 *.battle 记录，有记录即中止。

发布锁覆盖比对、暂存、停服、目录切换和复查。游戏短暂停服，扩展有变动时同步切换并重启 Directus。检查游戏、Directus、镜像服务及两个 HTTPS 入口的版本与临时凭据响应。上线后另验本次改动入口。

启动或复查失败时脚本尝试自动恢复并复查。若机器中断，先检查打印的 `/srv/pazuani/release-*/` 目录和当前服务。停受影响服务后，将已切换的新目录移到空位置，将该次的 `previous` 放回 `current`，有 `previous-extensions` 时放回 `directus/extensions`。若发布清单已切换，用同次 `previous.json` 恢复 `published.json`，首次发布则移走新清单。启动服务后运行 `--check`。程序恢复不回退玩家账目。

> 门户鉴权仅保护管理入口。部分游戏接口仍信任客户端身份，测试 SDK 可发放物品。

## 个人试玩入口

原 IP 站点和管理端保持不变。Nginx 的 zz-pazuani-personal.conf 单独监听游戏 443，限定 Host 为 223-254-150-120.sslip.io，后端沿用已登记的 IP Host。独立证书使用原 ACME webroot，pazuani-personal-cert-renew.timer 每日检查续签，成功后校验并重载 Nginx。原 pazuani-cert-renew.timer 仅更新 IP 证书。核对两个入口及两个定时器，不要把直连测试包当作生产身份认证。详见[个人试玩版](CLIENT_WEBVIEWS.md#个人试玩版直连)。

新档创建在 acquire_starter 中会读取 recovery_rules。旧版 per_commander_level 公式会令 savedata_create 返回 400。正式服已按用户确认采用新库初始士气 20、每 3 级加 5、每 180 秒恢复 1，未改玩家余额。发布前以服务账号只读加载 numeric_rules.load_recovery_rules，核对 1、3、4、7 级上限为 20、20、25、30。仅校验代码摘要无法发现旧配置。

## 管理门户

8080 原样代理到 Directus，使用 [Directus 默认首页](https://directus.com/docs/configuration/general)。不设置 ROOT_REDIRECT 覆盖，不重写工作室路径、静态资源或前端脚本。443 继续隔离管理接口。

Directus 与游戏共用 pazuani。原生集合为 stars、chara_boost、login_rewards、gift_campaigns、player_saves、draw_pool_config、story_schedule、characters、character_models、character_parameters、character_skills、item_master、skill_type_labels、skills、skill_effects、specials、special_effects。其余表的管理边界见 [95 张游戏表管理审查](DIRECTUS_TABLE_AUDIT.md)。

1. 先备份并初始化游戏库。游戏监听 127.0.0.1，trusted_proxies 只列可信代理。把独立随机密钥（可用 secrets.token_urlsafe(56)）写入 runtime/private/wiki-gateway.key，仅服务账号可读。游戏服务启动时加载，缺少时拒绝管理请求。
2. 独立部署 Directus 12.8.0 和 Node.js 26。配置 DB_CLIENT=mysql、DB_DATABASE=pazuani、独立 SECRET、PUBLIC_URL 为包含 :8080 的 HTTPS 外网地址、HOST=127.0.0.1、PORT=8101、SESSION_COOKIE_SECURE=true、REFRESH_TOKEN_COOKIE_SECURE=true。与游戏共用 127.0.0.1 上的 MySQL，移除旧的云端 DB_SSL__* 设置。MySQL 迁移连接应开启 explicit_defaults_for_timestamp，允许多个连接。在启动前设置 DB_EXCLUDE_TABLES，列出十七个原生集合 之外的全部游戏表。不要让旧的 Django 排除设置覆盖它。tools/rds.py backup 只处理游戏表，directus_ 系统表及 uploads 单独备份。
3. 将发布包 game/admin/directus 下的七个扩展目录安装到 EXTENSIONS_PATH。PAZUANI_PRIVATE 指向游戏私有配置目录。在 Directus 配置「资料编辑」「游戏管理员」角色，授予应用访问权限，不授予系统管理权限。把两个角色 UUID 分别设为 PAZUANI_EDITOR_ROLE、PAZUANI_MANAGER_ROLE。重启后在项目设置的模块栏启用 content 和 pazuani。Directus 系统管理员可管理账号及全部游戏数据。扩展按服务端身份校验每次请求。
4. Nginx 的 80 端口除 ACME 验证外，通过 308 将原路径及参数转到 HTTPS 443。443 只代理游戏和资源，/admin 与 /pazuani/ 返回 404，移除 Cookie、Authorization 与网关密钥头。现网游戏回环仍按内部 http 来源校验，Nginx 终止 TLS 后将 X-Forwarded-Proto 设为对应的 http。8080 使用同一 IP 的证书并仅转发给 Directus，Host 与 X-Forwarded-Host 包含 :8080，覆盖 X-Real-IP、X-Forwarded-Proto、X-Forwarded-Port 和 X-Forwarded-For，移除客户端网关密钥头。保留证书续期和代理压缩。服务只允许写入 Directus 的 uploads 与 node_modules/.directus 缓存目录。禁止客户端直连内部服务。
5. 在 8080 端口，/admin/pazuani 进入游戏管理，/pazuani/catalog 提供访客图鉴。资料编辑能维护武将、技能、必杀、道具、剧情，查看模型和星级。游戏管理员另有玩家（含好友）、卡池、武将加成、登录奖励和礼包入口。道具在 /admin/content/item_master 中使用原生列表、表单和修订历史。武将、剧情、技能与必杀使用下述原生表单。其余管理数据由 /pazuani/api/ 转发至游戏 /admin/api/，所有游戏修改沿用事务、版本控制及缓存刷新。Directus 集合修订记录不覆盖这些游戏写入。

### 道具试点与同库切换

- 游戏进程启动只读取业务数据和补齐初始记录，不检查全库表清单、不执行 DDL。结构管理使用显式的 initialize、check 和数据库部署工具。客户端 6.3.0 的 INetReqUseItem_methods.txt 构造及 req 只提交使用请求的 item_id、num 等参数。库存和使用类型映射、礼包展示和发放依据见 [礼包规则](GIFTS.md)。这次只变更管理入口，不开放使用接口或改变游戏回包。
- 从旧双库切换时，先保留旧服务配置、扩展和原库。仓库根目录设置 PYTHONPATH 包含 src 和根目录，运行 `python tools/directus_merge.py --runtime runtime` 预检。目标必须只有游戏表，来源必须是 pazuani-wiki 的 33 张系统表。停止 Directus 后再加 `--apply` 执行一次。工具在目标库重建系统表及外键，逐表核对复制行数，配置 content、道具字段和角色权限，不改游戏表。DDL 隐式提交，若中断须先核对目标系统表，禁止盲目重跑。
- 设置 EXTENSIONS_MUST_LOAD=true，确认七个扩展均启用。DB_EXCLUDE_TABLES 是逗号分隔的游戏表名（道具试点 94 张，技能与必杀上线后 89 张，武将上线后 87 张，剧情上线后 86 张，卡池上线后 85 张，玩家上线后 84 张，运营集合上线后 81 张，星级上线后 80 张，武将四入口上线后 78 张），新增表时同步更新。用 Directus 的 getSchema 验证非系统集合与已部署清单一致。排除列表只约束 Directus 数据模型，数据库账号授权须另行管理。若需回切，停后台、恢复旧连接和旧扩展再启动，保留支持同库的游戏服务。切换后的账号、策略及修订不会同步回旧库。
- 两个业务角色在道具集合仅授予 read、update。Directus 12.8 基础集合权限用全部字段，编号和使用类型在表单中只读，服务端 Hook 限定 name、txt、ctgry_id、icon_id。旧网关的 items 通道已关闭。核验时需检查未登录访问、批量写入、创建、删除、修改使用类型均被拒绝。
- 原生表单通过 setFieldValue 将打开时的五列原值作为 _original 随改动一起提交。单条 PATCH 在外层事务中锁行，核对原值并调用 ItemsService，保留权限校验、活动和修订。_original 不入库。道具资料按请求读库，不需要刷新武将目录。升级 Directus 后用隔离库以资料编辑登录，打开编号 0，连续两次修改名称并按 Ctrl+S 留在页面，确认两次均为 200，第二次原值为第一次保存的名称。另一会话拿旧值保存应返回 409。正式库不做试写。

### 技能类型、技能与必杀原生表单

原版 6.3.0 的 `MyPageCharaStatusDetailTask_methods.txt` 第 59–64、508–511 行读取武将详情中的必杀和技能槽，974–977 行读取必杀类型，1216–1227、1340–1351 行把名称和说明写入界面。类型索引与协议值的转换见 `game/puzzle_rules.py`，不把类型文案当成武将技能名。标签表首次填充复用原后台的 `_type_rows`，包括既有项目还原文案，保留人工编辑，不新增原服规则。

|内容入口|可编辑内容|保存后生效范围|
|---|---|---|
|技能类型 skill_type_labels|已有类型的名称与说明，类型索引固定|只更新详情版本，不改类型枚举、技能数值或武将目录|
|技能 skills、必杀 specials|名称与说明，按 effect_id 链接对应效果|校验完整目录，提交后发布新武将快照并更新全局详情版本|
|技能效果 skill_effects、必杀效果 special_effects|现有共享效果的协议字段|按类型校验数值范围及枚举，刷新所有引用者的详情|

1. 已完成同库切换的环境先执行 `python tools/directus_abilities.py --runtime runtime` 预检。暂时停止 Directus，用 `--apply` 在同一事务内写入缺失标签、五个集合、字段、列表和两个独立策略的 read、update 权限。工具不会改表结构，检测到已有配置会拒绝重复安装。
2. 更新 Python 服务和全部扩展，DB_EXCLUDE_TABLES 使用 `tools.directus_abilities.EXCLUDED` 的逗号拼接结果，关闭 Directus API 响应缓存。保留原本的可信回环配置、同源校验和网关密钥。若回切，先停止后台，恢复原扩展和排除列表再启动。保留已写入的标签及定义，避免覆盖后续编辑。
3. 保存时只允许同源单条 PATCH。Hook 检查当前角色、集合更新权限及原始快照，然后经私有接口调用游戏服务。Python 在事务内重验原文或完整效果值，拒绝过期编辑、非法类型和重复技能等级。网关异常不改走普通 CRUD。五个集合的写入不生成 Directus 修订，不能用修订回滚游戏资料。旧 Vue 资料页面及通用转发入口已撤下。
4. 隔离验收需要临时 MySQL 8、Node 26、`artifacts/directus-lab` 下的 Directus 12.8.0 和 Python Playwright。可设置 PAZUANI_TEST_BROWSER 指向 Edge，执行 `python -m tests.directus_abilities`。它会新建临时双库并合库，检查两个角色、访客隔离、并发冲突、网关异常、发布版本与实际浏览器表单，退出时关闭测试实例。线上仅核对已部署集合、权限、数量和入口，不提交测试文案。

### 武将图鉴与子表

内容管理中的「武将图鉴」是可直接打开的父表。展开后依次显示「武将模型」「武将属性」「武将技能」。四表按同一个武将 ID 一对一读取。游戏管理页也可点击「武将图鉴」标题进入父表。

原版 6.3.0 的 `MyPageCharaStatusDetailTask_methods.txt` 第 57–64 行读取库存实例的参数与技能，194–197、470–472 行读取名称，290–298 行读取觉醒参数，508–511 行区分技能槽。后台只编辑定义，不改库存实例、发现记录和解锁条件。图鉴号、模型 ID 与武将 ID 独立维护，觉醒图与换装图在同一表单分别配置。

| 内容管理入口 | 编辑范围 |
|---|---|
| 武将图鉴 `/admin/content/characters` | 名称、图鉴号、星级引用 |
| 武将模型 `/admin/content/character_models` | 基础、觉醒和换装模型号，图片只读。同一入口可切换原生卡片与立绘预览 |
| 武将属性 `/admin/content/character_parameters` | 属性、加护槽上限、消耗、等级上限、生命、攻击、回复、成长率和初始觉醒数值 |
| 武将技能 `/admin/content/character_skills` | 四个技能槽和本武将的必杀参数覆盖。共享必杀 ID 只读，技能内容仍在技能库维护 |

- `definition_statements.sql` 按武将 ID 读取模型、属性和技能，并按引用展开定义。Directus 通过 `characters.star_id → stars.star_id` 选择星级，ID 0 对应一星。`character_skills.skill_1–4 → skills.id` 可选择已有技能，`special_id → specials.id` 只读。技能与必杀的 `effect_id` 分别关联 `skill_effects.id` 与 `special_effects.id`，保留只读跳转。类型编号有协议换算，模型号引用资源，均不直接关联同号的武将或技能。
- 详情显示头像、名称、图鉴号和武将 ID，点击其他入口可切换到同一武将。可用武将名称、ID 和图鉴号搜索，模型页另支持三种模型号。生命值以十进制文本传输，避免浏览器丢失 64 位整数精度。
- 运行 `python tools/directus_characters.py --runtime runtime` 预检。备份 Directus 元数据、配置和扩展后，停管理服务并加 `--apply` 执行。四张表都从 DB_EXCLUDE_TABLES 移出，部署 hook、interface、module 和 models 扩展后重启 Directus。首次安装创建只读虚拟列 character_models.identity，已有卡片继续通过该关联取标题。两种资料编辑角色均可读取四表和通过单条表单修改对应字段。
- 保存时用原始版本校验基础资料、成长、基础模型、觉醒模型、换装模型、加护和实际必杀参数。事务内校验礼包、持有人、资源和规则，重解析完整目录，提交后由 atlas.edit 发布并刷新列表和该武将详情。失败保留原快照。禁止通用增删改和批量写入，游戏写入不生成 Directus 修订。

### 剧情原生表单与武将预览

原版 6.3.0 的 `INetReqAdvPartData_methods.txt` 第 7–34 行以 adv_part_id、area_id 查询剧情，`EventPlayTask_methods.txt` 第 232–239、378–404、1212–1214 行区分事件请求、出场角色模型读取与播放回执。`INetReqSetAdvPartPlayFlag_methods.txt` 第 7–34 行另传 adv_part_id 和 event_type。后台编辑不写玩家进度和赠礼凭据。

- 在武将集合上线后执行 `python tools/directus_stories.py --runtime runtime` 预检。检查所有普通篇章各自对应一个事件，且完整覆盖 75 个事件。停止后台后加 `--apply` 写入 Directus 元数据，从排除清单移出 story_schedule，更新游戏服务和五个扩展。保持 story_edits、story_actors 等表隐藏。
- 打开 /admin/content/story_schedule。列表将 payload 显示为当前生效的篇章名，支持按名称和篇章号快速搜索。编辑时的名称、角色、对白和图层经游戏服务校验后，只写 story_edits。前置条件和事件关联固定。角色模型及星级是共享配置，角色名称不可改。对白使用重复列表逐条编辑，时间轴为 JSON。
- 全部剧情共享一个版本。保存时先验证图、角色与脚本，编译并回读 XML、TXT 资源，再按版本条件提交。重新读取覆盖层，脚本解析和资源包重写缓存按内容命中，游戏资源按新字节生成 ETag。不会覆盖原始资源，也不生成 Directus 修订。
- 武将图鉴默认以原生卡片显示名称、图鉴号、星级和小头像，按图鉴号排序。切回表格可沿用个人表格设置。Directus 查询钩子以当前用户权限按本页武将 ID 从武将模型批量读取头像文件元数据，不在武将图鉴表重复保存图片。升级已有四表后台时，部署 hook、module、models 并执行 `tools.directus_characters.catalog_views`，移除旧的全局模型资源书签，保留个人书签。
- 武将资料按名称、图鉴号、武将 ID 和基础、觉醒、换装模型号搜索。使用原生 cards，图像来源选「小头像」，按图鉴号排序。表单按基础、觉醒、换装三行显示小头像和立绘。character_models 的 avatar 和 portrait 依据 model_id 生成文件 UUID，awake_avatar 和 awake_portrait 依据 awake_model_id，costume_avatar 和 costume_portrait 依据 costume_model_id。这六个字段均为 MySQL 只读隐形虚拟列，原有种子导入与游戏字段投影不变。模型修改仍走游戏校验与缓存刷新，重新读取时自动关联。安装时对全局和个人的未命名视图追加独立武将筛选，排除觉醒专用模型 5103 和附属资源记录，保留原排序、附加筛选和个人书签。清空筛选仍可查看底层记录。
- Directus 12.8 的禁用图片控件使用 `mix-blend-mode: luminosity`。安装工具在项目自定义 CSS 中仅对武将六个图片字段恢复 `normal`，保留只读、禁止上传和替换、保存时拒绝改图的限制。更新已有项目时可在事务中单独调用 `tools.directus_avatars.install_image_display`，无需重建关联或重新解码。
- 公开图鉴 `/pazuani/catalog` 先按游戏目录筛选允许公开的武将，再按当前页批量读取 Directus 文件关联，缓存文件名 60 秒。原版安卓 Common/Utility_methods.txt 的 GetSCharaFilePath、GetLCharaFilePath 分别定位小头像和立绘。网页首行优先请求头像，其他头像按可见区域延迟请求，点击时才读取立绘。游戏下发的 AssetBundle 保持原样。
- 图鉴通过 `character_models.avatar` 和 `character_models.portrait` 复用 Directus 本地文件库中的 PNG。游戏进程须能读取该目录，默认路径为 runtime 同级的 `directus/app/uploads`。不同部署路径用 `PAZUANI_DIRECTUS_UPLOADS` 指定。头像首次请求时由 Pillow 在内存中编码成 128 × 128 WebP，按源文件内容和编码版本生成浏览器缓存地址。进程只缓存最近 2,048 张，不写压缩图文件，无需生成或迁移缩略图和索引。文件库和数据库须一起迁移。
- 安装星级与武将表后，用 `python tools/directus_avatars.py --runtime runtime --assets current/game/assets --cache directus/avatar-sync/cache --uploads directus/app/uploads` 预检，目录须与实际资源和 Directus local 存储一致。备份视图和扩展，加 `--apply` 安装，更新 hook 和 interface，移除 directus-extension-pazuani-layout 后重启后台。先校验并发布文件，再注册虚拟列，最后在同一事务内更新 Directus 元数据。批量导入直接写本地 PNG 和 directus_files 元数据，使用专用文件夹「武将小头像」和「武将立绘」。当前基础权限按整张表生效，仅给资料编辑和游戏管理员增加文件读取权限。文件库须专用于可共享的游戏图片，勿放私密文件，安装与同步检测到其他文件夹的文件会停止。
- 更新资源后用同一命令加 `--sync --apply`。同步工具随服务包发布到 current/tools。按部署路径安装并启用 current/tools/pazuani-avatar-sync.service，更新单元后执行 systemctl daemon-reload，游戏服务启动后自动同步。全量解码可先用 `python tools/render_avatars.py --runtime runtime --assets current/game/assets --target directus/avatar-sync/cache --workers 3` 独立暂存，再用安装命令核验。按资源包和解码元数据摘要重用预览，PNG 变化后更换磁盘文件名并刷新 modified_on，文件 ID 不变。缓存和 uploads 需可写。同步任务只读游戏资源。三类模型均按各自的明确配置生成图片。觉醒模型为 0 或换装模型为 NULL 时，对应的两个文件关联为空。变更模型后虚拟列自动更新，新资源需同步文件库。
- 安卓 6.3.0 的 Common/Utility_methods.txt 中 GetSCharaFilePath、LoadSCharaTex（1290、1543–1588）按模型定位小头像，检查本地资源，缺失时请求资源包。MyPageCharaStatusDetailTask_methods.txt 的 AddSCharaTexCache（581）记录头像缓存入口。同文件 GetLCharaFilePath、LoadLCharaTex（1302、1489–1534）按模型号定位立绘包并请求加载。StockChara_methods.txt（113–151）区分 costume_change_id 与 awake_model_id。后台保留觉醒和换装两个独立字段，不按编号差值推算用途。游戏切图门槛未定，不修改玩家状态、协议及游戏选图规则。游戏仍下发原 AssetBundle，Directus 的 PNG 仅供后台展示。

### 模型资源与星级

- 在「武将模型」右侧的布局选项切换「立绘预览」，切回卡片即可按武将浏览。模型来自 atlas 的资源清单、基础模型和觉醒图片引用的并集。按模型编号、武将名称或武将 ID 检索，使用资源状态筛选。点击卡片预览立绘，点击关联武将进入原生表单。未关联资源不会创建武将。头像和立绘按摘要取图，页面回到前台或点击刷新时重新核对清单版本。
- 星级集合 stars 只读，按显示星数排序。ID 0 对应一星，ID 2 到 7 对应同值星数。武将编辑仍走原服务端校验和目录发布。固定映射来自数据库定义模块的 STAR_LEVELS，用户同意补齐缺失映射。登记工具发现冲突即停止。
- 运营集合部署后，仓库根目录把 src 和根目录加入 PYTHONPATH，运行 `python tools/directus_resources.py --runtime runtime` 预检。备份旧扩展和配置，停止后台后加 `--apply`，同一事务补齐星级、注册原生只读字段和权限。只从 DB_EXCLUDE_TABLES 移除 stars。安装 models 布局并更新 module、hook 和新环境用的 seed.json。启动 Directus 后核对两种角色与访客权限。原管理模块仅提供导航。

### 运营原生集合

- 游戏管理员分别打开 /admin/content/chara_boost、/admin/content/login_rewards、/admin/content/gift_campaigns。默认「运营表单」布局使用 Directus v-form 编辑完整配置。表格布局用于按列筛选、查看单条记录。切回运营表单时按完整批次加载，筛选不会删除其他记录。单行写入和批量 CRUD 被禁止。保存由同源游戏网关调用原管理命令，游戏服务返回已提交配置和新版本。冲突时保留修改，重新读取需确认。活动按 UTC 秒处理。管理写入不生成 Directus 修订。
- 用户指定武将加成和登录奖励使用独立自增 id，唯一键分别为 (chara_id,start_date)、(period,ordinal)。同一业务键再次发布保留 ID。礼包沿用原活动编号和回归重新排期规则。版本、奖励明细、素材和玩家领取记录不作为独立编辑入口。
- 在玩家集合部署后，从仓库根目录设置 PYTHONPATH 包含 src 和根目录。运行 `python tools/directus_operations.py --runtime runtime` 预检。备份两张表的 DDL 和数据、旧服务与扩展，停止后台写入，加 `--apply` 执行迁移和元数据登记。MySQL 的两次 ALTER 各自提交，工具识别已完成的主键变更。新库建表直接采用新结构。服务运行时不探测或迁移表结构。更新 statements.sql、chara_boost.py、login_rewards.py 并重启游戏服务。安装 operations 布局，更新 module 与 hook，只从 DB_EXCLUDE_TABLES 移除上述三张表，启动 Directus 后检查权限、列表和版本。

### 玩家原生集合

- 卡池登记完成后，在仓库根目录把 src 和根目录加入 PYTHONPATH。先执行 `python tools/directus_players.py --runtime runtime` 预检，停止 Directus 后加 `--apply` 注册集合、字段、只读权限和默认布局。仅从 DB_EXCLUDE_TABLES 移出 player_saves，安装 players 布局并更新 module 与 hook，启动 Directus。游戏服务不需要重启。
- 游戏管理员打开 /admin/content/player_saves，在「玩家分栏」使用集合搜索和筛选。只读列为存档 ID 和初始武将。若切换到表格布局，切回「玩家分栏」可继续管理。好友关系在玩家的好友标签查看。表单由 Directus v-form 按已初始化的分区生成。五槽编队、撤销删号和完成教程保留专门操作。
- 编辑停顿五秒、手动保存或切换玩家和标签时提交。不同分区依序核对版本，钱包与道具在同一事务校验旧值。冲突时停在当前存档，可重新读取并放弃未提交的改动。成功后重读当前分区，不启用共享缓存，不刷新无关图鉴，不生成 Directus 修订。禁止直接增删改 player_saves，其他存档表继续排除。

### 卡池原生集合

原版 6.3.0 的 `INetReqBillGacha_methods.txt` 第 7–59 行、`INetReqBillStepUpGacha_methods.txt` 第 7–48 行和 `INetReqBillBossGacha_methods.txt` 第 7–49 行区分普通、特赏和首领抽取的入参及响应。特赏传入 gacha_id、isUseItem、select_stepup、real_gacha_id。后台编号、权重及共用入口切换沿用项目规则，不更改原请求和历史凭据。

- 在剧情集合上线后执行 `python tools/directus_pools.py --runtime runtime` 预检，停止后台后加 `--apply` 登记集合。仅将 draw_pool_config 从排除清单移出，更新 Python 服务和扩展。名单、版本、每日免费次数、首领配置及历史表不单独开放。
- 游戏管理员使用 /admin/content/draw_pool_config。新建时只选入口并填写标题。特赏由服务器分配编号，固定入口不得重复。打开单条表单后按名称或编号搜索可用武将，整组保存名单和设置。百分比表示当前名单的权重占比，实际抽取还会核对资格、保底和活动箱状态。共享面板的重叠切换需确认并单独保存启用开关。
- 保存版本覆盖创建序号、配置、面板冲突和名单版本。原生单条删除确认也携带打开时的版本，禁止批量写入。Python 持有管理锁，在同一事务内验证名单与配置，失败时整组回滚。列表和详情按请求读取生效状态，Directus 响应缓存保持关闭。游戏在抽取事务内读取权重并按当前目录过滤，无需重建武将缓存。既有活动箱按原重置规则更新。游戏服务写入不生成 Directus 修订。

### 首页与昵称并发回归

原版 6.3.0 的 `INetUpdateMobaName_methods.txt` 第 17–43 行与 `INetHomeParam_methods.txt` 第 276–335、407–454 行对应独立请求。服务端并发处理时，昵称初始化与首页都先锁定同一玩家存档，再读取账号昵称，避免两者互等造成 MySQL 1213。没有存档时仍初始化账号昵称，不创建存档。

## 服务端发布包

在仓库根目录执行 `python tools/package_server.py artifacts/pazuani-server.zip`，输出路径须为新文件。打包前备齐仓库 `runtime/` 中的两份清单、资源目录和预览素材。发布包自带 Directus 扩展和游戏资源，Python 进程独立启动。

运行环境需提供 Python 3.12 或更高版本、`game/requirements.txt` 中的依赖和 MySQL 8。安装目录、依赖安装方式、进程管理和网络入口由服务器自行安排。默认状态目录是解压目录同级的 `runtime/`，可在以下命令后追加 `--runtime 路径` 指定同一个持久目录。

| 命令 | 用途 |
| --- | --- |
| `python server.py configure` | 交互配置监听地址、访问范围和 MySQL 连接 |
| `python server.py initialize` | 在已创建的空库中初始化表和定义 |
| `python server.py check` | 校验配置和数据库 |
| `python server.py` | 启动服务 |

更新时替换发布目录，保留状态目录和数据库。资源清单按文件内容维护版本，搬迁时一并保留 `resource-versions.json`。

## 监听与访问范围

HTTP 直连时在 configure 中将代理地址留空。以下 `runtime/private/listeners.json` 示例只允许指定网段，请按实际情况填写地址和访问范围。

```json
{
  "bind": "0.0.0.0",
  "port": 80,
  "public_origin": "http://play.example.org",
  "trusted_proxies": [],
  "networks": ["192.0.2.0/24"]
}
```

- port 省略时为 80。public_origin 填外部地址，非标准端口须写明，不带路径。networks 是游戏、资源和管理端共用的客户端 IPv4 CIDR 列表。
- trusted_proxies 为空时按 TCP 对端校验来源，忽略转发头，仅支持 HTTP。指定代理 IPv4 后只接受这些代理的连接，代理须覆盖 X-Real-IP 和 X-Forwarded-Proto。两种模式均校验 Host。
- 管理写请求仍须提供与公开地址一致的 Origin，游戏请求不接受浏览器 Origin。资源由游戏服务处理条件请求。
- configure 交互写入 runtime/private 下的 listeners.json、mysql.json 和 mysql-password.txt，覆盖现有同名配置。密码隐藏输入。只允许服务账号读取私有目录。管理网页没有配置读写入口。
- mysql.json 必填 host 和 user。数据库仅由后端主动连接，不提供 HTTP 入口。默认使用 MySQL 端口 3306，非标准端口可在文件中指定 port。游戏服务仅接受回环 IP，configure 固定为 127.0.0.1。主库使用本机 MySQL 8 的 pazuani 库与 InnoDB。已有云端数据时按[单机主库与云端恢复](MYSQL_MIRROR.md)执行首次克隆。check 校验配置、数据库连接及表结构，不建表。全新空库先用 initialize 初始化。配置缺失不会切换到文件数据库。
- 在 runtime 下单独提供 original-cipher.key 和 original-signature.key。搬迁时保留最新的 resource-versions.json、私有配置、密钥及可选的 quest_v63000.json。更新代码时重新安装包，整组替换资源及两份清单，不覆盖服务器的版本记录。

## 后台缓存

武将列表和详情使用独立版本号。扩展启动、手动刷新、保存后及无待保存内容的标签页重新激活时读取轻量版本清单。列表与详情的请求带上 v 参数，版本命中时可使用一年期私有缓存。离线导入后重启游戏并刷新管理页。

后台详情只查询目标武将及其关联定义。列表通过一次关联查询获取各武将的恩惠上限，列表与详情沿用同一套版本校验。完整图鉴加载与保存后的全量校验保持不变。

管理页预加载带内容版本的图片清单。头像、立绘和模型预览的版本由对应资源包内容、模型和渲染版本决定，属性和必杀图标按裁剪、着色后的 PNG 内容生成版本。修改资源后随发布重启服务，修改图片渲染算法时同步更新渲染版本。重新打开管理页即可获取最新清单。保存武将模型变更后，当前页面会立即使用新模型的版本。

图片 URL 通过 `v` 指定版本。清单和图片的版本匹配时，响应使用 `private, max-age=31536000, immutable`，浏览器正常命中有效缓存时无需发起校验请求。无版本或旧版本图片仍按最终 PNG 的 ETag 校验。代理应保留这些响应头。

当前公网入口对后台脚本、样式和 JSON 启用 gzip。带内容指纹的脚本、样式可在浏览器缓存一年。入口 HTML 和未启用版本缓存的业务 JSON 响应保留 no-store。

## 服务运行说明

> **当前开放范围**　[185/187 条签名 POST](V63000_ROUTES.md)包含登录、创档、[教程](FIRST_PLAY.md)、[编队和好友](FORMATION_LIVE.md)、[邮件](MAIL_LIVE.md)、[物语](STORY_V63000.md)、普通合战、武将养成、库存、[曜日合战](WEEKDAY_BATTLES.md)、[挑战战](CHALLENGE_BATTLES.md)、[棋盘活动](BOARD_EVENTS.md)、[任务](SECONDARY_LIVE.md)和[道具与抽取](SHOP_LIVE.md)。关卡、掉落和点数恢复含项目推断。未开放的模式即使有后台配置也不能发奖。

## 登录奖励

打开「登录奖励」选择 UTC 月份，点击配置，使用卡片选择两、魂玉或友情点并填写数量。可用首项填充空白，再逐次调整。保存整月后立即生效，清空当月也需要保存。初始未配置时不发奖。详见[发放、邮件和原版核对](LOGIN_BONUS.md)。

## 武将加成

在管理后台打开「武将加成」，新增活动，按武将 ID 或名称选择可用武将，填写 UTC 起止时间和攻击倍率，勾选普通关卡、讨伐、生存或强敌，点击「保存全部」。倍率须能以客户端单精度表示且大于 1。结束时间不计入活动，同一武将可安排首尾相接的活动。不同玩法若在同一时段采用相同倍率，请勾选在同一项内。

初始列表为空。配置对全服生效，不要求玩家持有该武将。删除活动后同样需要保存。保存成功后的下一次 `request_chara_boost_data.php` 查询即按新配置返回，已加载的客户端何时刷新由原版请求时机决定。若发生版本冲突，请先记录未保存的修改，再重新读取。

更新时替换发布包和扩展并重启对应服务。运行 `node --test tests/directus.test.mjs` 校验扩展权限。


数据库采用当前结构，不自动迁移旧数据，也不自动删除数据库文件；旧运行库需由操作者核实后单独处理。signed 身份及约束见[架构说明](ARCHITECTURE.md)。日志与游戏日期使用 UTC。

定义库中首页规则的 `initial_display_name` 控制新存档的自建默认显示名（默认为 `Player`）。已有存档首次使用首页时，会在首页业务事务内校验已有设置，并将缺失（NULL）的名称持久写入，再读取首页；不依赖名称更新请求的发送顺序。名称更新请求复用同一条件写入，不覆盖已有名称，不创建存档或补造设置。缺少设置、设置无效或编队不可用仍明确报错；这不是启动时批量迁移或响应临时默认值。

游戏状态保存在 MySQL，日志和部署配置保存在 `runtime`，不提交到仓库。限制该目录仅授权用户和系统访问。

新闻无需密钥文件即可启动。`original-cipher.key` 和 `original-signature.key` 是游戏客户端协议的加密/签名密钥，与 MySQL 凭据和 APK 构建签名各自独立；它们必须是与目标协议匹配的一对可信密钥。不要生成伪造值，也不要从备份恢复。默认不配置时服务正常启动，该协议的版本/签名接口明确返回 503；只提供其中一个密钥时拒绝启动。固定测试 APK 的签名流程不受影响。

### 普通合战、养成和卡池

1. 新档完成教程后可进入[随包普通合战](NORMAL_CAMPAIGN.md)，默认 35 个合战、137 个区域、880 波。运行目录的 UTF-8 文件 `battle_v63000.json` 可整体替换排期。文件不存在时读取随包数据。已提供文件但内容无效时拒绝普通关卡请求，详见[配置约束](BATTLE_LIVE.md#普通关配置)。
2. 新库写入 35 种进化素材定义，[曜日合战](WEEKDAY_BATTLES.md)按日轮换五系。按[掉落规则](BATTLE_DROPS.md)核对 `gift_materials` 的 ID、图标和库存容量。素材用于[进化或出售](GROWTH_LIVE.md)，武将可用于强化、觉醒或[寄存与出售](STOCK_LIVE.md)。已有库不会在启动时补写新库定义。
3. [助战点数](SUPPORT_NOTICE.md)由战后 066 入账，006 消费被借用方通知。[友情和黑卷池](FRIEND_DRAW_LIVE.md)在完整新库首次启动时启用。已有库按实际开关与配置生效。教程赠送的道具 22 可在黑卷池使用。

排查通信错误时同时核对 HTTP 状态和签名业务码。路径与模式见 [v63000 接口清单](V63000_ROUTES.md)。

### 首领召唤

签名业务错误会记录 WARNING、路径、response_id 和原因。HTTP 200 仅代表传输成功。玩家管理页可在 7 天内撤销删号申请。MySQL 启动时若只缺 account_deletions，服务会创建该空表，需有建表权限。后台撤销沿用后台的受信任网络限制。

新建库随主结构创建 boss_offer。已有 MySQL 主库在更新服务前，从仓库根目录设置 `$env:PYTHONPATH="src;."`，运行 `python tools/rds.py add-boss-offer`。该命令核对主库和表结构，仅新增空配置表，不写入价格或玩家数据。

新库首次启动会依据已发布定义准备常驻卡池。调整时在后台「指定首领卡池」保存武将和权重，填写单抽价格与 stock，再启用。两个字段均须明确填写非负整数。关闭、缺少配置或目标不可用时，签名错误的 description 和服务端日志给出原因。名单、价格和开放时间在发放前再次检查。主线首领另须有对应通关捕获记录。首次免费或零价用直接抽取，正价用现有订单，未接入外部支付。不会扣除友情点。

v63000 的 MyPageBossGet 在 0x5BDAAC 附近按区域和武将 ID 请求参数，0x5BDB90 将 web_page_view_chara_id 与当前武将 ID 比较，0x5BD334 根据 cost 是否非零设置 bill。NetworkManager.RequestBillBossGacha 传入 chara_id、chara_lv、area_id。结果展示 get_chara，0x5BD664 和 0x5BE2B0 按 boss_get 分支。页面未见读取参数响应偏移 0x14 的 stock，不能推断为库存。

按用户指定，目标须在当前可抽名单内，每次按完整名单的有效权重独立抽取，命中目标才返回 boss_get=true。stock 原值透传，不限次、不扣减。价格和权重来自后台，未确认原服定价和概率。

签名接口 `request_stock_friend.php` 返回好友、收到的申请和助战使用记录。待审批数量与 `request_friend_top.php`、主页共用同一份数据。发送、撤回、批准及删除操作持久化到玩家库。启动时不再创建内置助战存档。

## MySQL 8 玩家和游戏定义库

先创建空的 `pazuani` 数据库，字符集使用 utf8mb4。执行备份时另备空的 `pazuani-backup`。发布包内的 `python server.py initialize` 和仓库工具 `python tools/rds.py initialize` 使用同一套初始化逻辑。新库需要建表、写入和重命名权限。

本版[道具邮件](MAIL_LIVE.md)需要全新 MySQL 8 库与新存档。旧版 `mail_rewards` 缺少道具字段，启动会拒绝该结构。

初始化数据 `database/seed.json` 来自仓库 v8 定义模板、默认剧情和本轮补齐的关卡与武将资料，共 31 张定义表、16,459 条记录。这是项目数据，并非原服数据库。首次初始化先建玩家表，再将定义导入临时表，逐行核对后一次性发布。已有完整定义不会被覆盖。日常读写以 MySQL 为准。

开发机在仓库根目录设置 `$env:PYTHONPATH="src;."` 后，可用 `python tools/rds.py check` 校验结构，或在全新库上用 `python tools/rds.py compare` 对照初始数据。已有编辑的库可能与初始数据不同。研究工具使用 `--runtime` 指向含 MySQL 配置的运行目录，预览后回滚，显式传入 `--apply` 才提交。需要对照模板的工具使用连接内临时表，需要 CREATE TEMPORARY TABLES 权限。

账号由数据库 INT AUTO_INCREMENT 分配。连接池按需建立，空闲保留至多 5 条，同时最多 10 条。写事务的玩家查询使用行锁。断线时不会自动重放写操作。

停服并确认没有其他写入后，使用同一 PYTHONPATH 执行 `python tools/rds.py backup`，只向空备份库复制主库表。反向恢复用 `python tools/rds.py restore`，要求主库为空。需具备源库读取权限以及目标库建表、写入、修改和重命名权限。完整复制并核对行数后才统一发布表。若中途中断，目标中可能保留 pending_ 前缀的表，需检查后再处理。该副本与主库在同一实例，不能替代实例级备份。复制包含游戏定义，资源和凭据需单独管理。

服务端回归需要 MySQL 8 的 `mysqld` 可执行文件。加入 PATH 或设置 `PAZUANI_TEST_MYSQLD` 为可执行文件的完整路径。测试自行创建临时数据目录、随机密码和回环端口，启动独立实例。退出时关闭实例并清理数据。无需已运行的服务或业务凭据。常规回归包括并发登录和事务回滚。

## MobageSDK

既有登录桥接用于隔离验证和用户批准的个人试玩包。MobageSDK 余额固定为 0。创建订单只登记本服商品与持有人，游戏端的确认请求校验并交付，重复确认重读结果，不赠通用货币。[本服免费商品与订单](SHOP_LIVE.md)不接入外部支付。

在仓库根目录运行 `python tools/mobage/build.py D:/Code/pazuani-mobage-test-20261219/src runtime/mobage-unsigned.apk`。输入限定为该版已解包测试工程，构建只修改临时副本。需要 JDK、Android SDK 36、Build Tools 36.0.0 和 apktool 2.11.1，可用 `--sdk` 和 `--apktool` 指定位置。输出路径必须不存在。使用测试签名安装到隔离设备，使用配置的游戏地址。未更换包名，不要覆盖其他安装。

- Android 端按安装生成随机设备标识，串行向 `/~app03/MobageSDK` 发送 JSON POST，字段为 `action`、`argument`、`device_id` 和 `session_id`。接口复用回环访问限制，拒绝 Origin，不需要游戏协议密钥。原版游戏请求仍需要配置密钥。
- `CheckLoginStatus` 和 `LoginDialog` 首次登录按项目规则由用户库 mobage_accounts.user_id 自增主键发号，在同一事务中绑定设备。用户指定新服从 100000000 开始，至 999999999 截止。九位数字存档和显式测试账号占用对应编号。自动分配超过上限时回滚，不绑定设备。删除账号不重置序列，事务回滚允许跳号。禁止为了整理空号执行 TRUNCATE 或降低计数器。v63000 的 GamePuzzle.Update 在构造士气请求前对 NetworkManager.m_UserID 调用 Int32.Parse（0x524804、0x5250FC），超出范围会导致开战后无法转珠。后续登录沿用并刷新会话。清除应用数据会更换设备标识。指定 `user_id` 仅可用于直接调用服务端函数准备隔离测试，HTTP 登录不接受指定账号。登出使 SDK 会话和删号权限同时失效。测试身份不具备真实认证能力。
- 返回的 `callback` 和字符串 `message` 交给 Unity。账号名称、好友、订单来自用户库。余额固定 100000，独立于游戏钱包。仅游戏下单接口签发测试订单。未发货的抽卡和换装订单可取消，已发货订单不可退款。重新下单需使用新幂等键。
- 界面关闭、排行榜、文本、广告及推送等按项目规则返回空数据、关闭或错误回调，部分注册操作无回调。不展示第三方界面，不投递消息，不同步外部数据。

发布版从 `game/assets/` 读取 `resource/`、`AssetList.txt` 和 `AssetListTutorial.txt`，缺少任一项即拒绝启动。开发版从仓库 `runtime/` 读取相同结构。以下素材路径以发布版为准。

服务未实现玩家战斗录像或战斗缓存文件的存储。当前教程流程仍持久化任务计数和首领结算相关数据，用于流程校验及重复请求去重，并非完整战斗录像；完整请求诊断如被主动启用，可能另行记录请求内容。

服务启动时在 `game/assets/resource` 按原版命名规则补登记立绘、头像、武将碎片、关卡背景、抽卡、主页、登录、标题和探索地图资源。补登记只提供按需下载，不扩大启动及教程预下载清单。新增文件后需重启服务。已禁用的资源不参与补登记。配置资源目录后，新抽卡只从立绘与头像均已登记的模型中选择，补制头像的武将同样参与筛选。补图不会发放武将或更改发现记录。

如需预下载指定探索地图，在所需的源清单中显式写入 `134217728,QuestMap/map_001,1,`，其中 001 可替换为 001 至 050。服务端为已发布文件补充版本和长度。默认清单仍按需加载地图。任一清单显式登记有效地图，会让启动回包的 `val01` 为 1，原包会按缓存状态检查当前整份清单，首次下载量可能较大。请勿把此选项当作首进黑屏修复。详见[预加载追踪](QUEST_PRELOAD_TRACE.md)。

### 资源增量更新与迁移

Android 6.3.0 可以在首次看到武将时，按模型编号分别请求 `No_数字` 和 `S_No_数字`。常规清单只省略这两类中版本为 0 且未列入教学的资源。照常登记路径、检查摘要、计算可用武将集合并保留原始资源。更新过的图片仍随清单下发，旧缓存可更新。教学资源、地图、非数字名称和其他 UI 沿用原配置。

2026-12-30 正式服 HTTPS 复核，常规清单由 2,779 项、143,627,347 字节减到 74 项、17,217,263 字节。教学清单保留 43 项、9,357,060 字节。设备已有缓存、后台换图或使用不同武将会改变实际下载量。未要求设备重装游戏或清除缓存。

PazuB 隔离 MySQL 新号实测从弁丸、四波教学、黑卷提示到 16.42 MB 下载确认，常规阶段 74 个不同的资源 GET 均成功，随后打开公告与本阵。另测编队、长按详情，清单外 89 号头像和立绘各自请求成功。证据为 `artifacts/duo19` 下的 B84select、B84portrait、B85gift、B85download、B85home 与 server85d.log。回环网络只验证下载量，不能用于预估公网耗时。

按用户指定的发布规则，首次启动以当前预加载包为版本 0 的基线。单个包的内容变化才将该包版本加一。教程和普通清单共享版本，同类别同路径只列一次。切换路径、修改文件时间或重启不会导致全量更新。下架后仍保留记录，恢复旧内容也按当前已发布内容判断。已有版本 0 的客户端若在首次建立基线前已经拿到了不同内容，服务无法从版本号识别这种差异。请先用此前发布的原包建立基线，再更新资源。

- 单一发布进程在启动时按逻辑路径计算 SHA-256，清单校验完成后原子替换 `runtime/resource-versions.json`。首次生成后务必持久化，损坏时停止启动。文件丢失会被视为首次发布，不能删除或随旧程序回滚。部署前检查版本记录和原包，停服替换资源后重启。运行中覆盖清单内的包会返回 503，避免新内容带着旧版本发出。
- 本机、局域网主机和云主机迁移流程相同。停掉旧进程，复制两份清单、resource 目录及最新版本记录，保留相同资源 URL，按目标主机配置数据库和凭据。先从允许的来源检查两份清单和资源，再切换流量。避免多个实例独立更新版本记录。更换域名可能影响客户端缓存键。
- 原版 6.3.0 ARM64 的 ResourcePath.SetResourcePath 在 0x6FED60–0x6FED90 将第四列读为 Int64。SystemIO.RequestDownLoad 在 0x6FFD9C–0x6FFDFC 对类型 1 检查文件及 PlayerPrefs，文件存在、已存版本不低于清单且未强制下载时跳过。下载协程通过 WWW 取包，在 0x703E58–0x703F1C 写文件并保存版本。缺失或强制下载仍需完整文件。只更新变化的包，不做包内差分。
- 清单和资源按实际响应字节提供 ETag，允许私有缓存，每次复用前校验。If-None-Match 命中返回 304 空正文，动态剧情按编辑后字节校验。消息时间戳保持 no-store。未确认原版 WWW 会发条件请求，清单外的按需包、无条件 GET 仍可能完整传输。不能用服务端的下载历史代替客户端缓存。


资源 URL 按登记的原路径精确匹配，区分大小写，不转换反斜线或百分号转义，不公开未匹配的本地文件。原版客户端实际请求的静态文件 `game\assets\resource\Message\MessageTimeStamp.txt` 按原字节发布到 `/~app03/AssetBundles/v63000/Android/Message/MessageTimeStamp.txt`，仅该固定路径允许带缓存参数查询；它必须位于固定资源根目录内，越界链接会被拒绝，已配置资源目录且加载时缺少该文件时，按客户端默认值返回五行 `0`（LF 分隔），不扫描或公开其余 `Message` 目录文件。资源 404 的 `HTTP error details` 保留实际路径（不含查询和片段），并以 `handler=resource`、`reason_code` 区分 `resource_catalog_not_configured`（未配置）、`resource_not_registered`（未登记）、`resource_disabled`（清单未启用）、`resource_file_missing`（启用项对应文件缺失，包括加载后被删除）；未登记不代表磁盘没有文件。文件不会因缺图而替换为其它人物、大图或空成功响应。

完整请求诊断默认关闭。需要诊断时，在受限目录中预先创建空的 `runtime\private\requests.jsonl` 和 `runtime\private\enable-diagnostics` 标记，再启动服务。该日志可能包含凭据，须严格限制访问并在使用后安全处理。

管理界面由 Directus 加载扩展，使用平台内置的会话和 API 客户端。

**后台没有登录保护**：能访问指定地址的受信任内网设备都能读取、修改后台数据。Host、Origin 和 JSON 校验只用于降低浏览器跨站写入风险，不是身份验证；不要对公网或不受信任网络开放。

玩家列表与编辑区分栏，切换玩家或页签时先提交待保存修改。资料编辑和活动配置使用显式保存。技能、技能类型和效果由各自的原生集合读取。星级与剧情前置关系只读。

后台列表点击列标题依次切换升序、降序和默认顺序，点击列内漏斗打开筛选弹窗，名称或玩家 ID 列的漏斗定位关键词。武将属性和星级分列显示。多项条件与已应用的关键词同时生效，先筛选和排序再分页。全部重置同时清除关键词、筛选和排序。武将 ID 和图鉴号可独立设置范围，并与属性和星级组合。范围包含上下限，任一端可留空，两端相同表示精确匹配。模型 ID、关联数、玩家的初始角色 ID、道具 ID、图标 ID、技能及必杀 ID 和技能数也支持范围筛选。道具、卡池、技能、必杀和技能效果使用各自的字段。

武将详情采用 Directus 原生表单。基础和觉醒的小头像、立绘按模型自动关联，只读显示。修改等级上限不重算已有实例的等级和经验。成长率列保存原始配置，玩家回包按[成长公式](GROWTH_LIVE.md#玩家武将的等级成长)处理模板值 1。修改定义会刷新服务内数据，直接修改 MySQL 数据则需要重新加载服务。

武将觉醒初始生命、攻击、回复、等级和费用系数可按当前服务器规则编辑，只影响之后授予的实例，不改现有玩家实例；达到配置的最高觉醒等级时自动设置满级标志。模型仅允许换成已有武将使用的非零模型，存在玩家数据或抽卡历史、或会导致剧情模型失去引用时拒绝更换；可选模型不保证资源存在。可在同一表单编辑觉醒和换装模型，特殊加成和出售值暂不开放编辑。

后台的“技能图鉴”和“必杀图鉴”分别使用 /admin/api/skills 和 /admin/api/specials。两页独立加载、筛选和编辑。效果接口分别使用 skill- 和 special- 前缀，拒绝类型不符的请求。旧版管理页面需刷新后再编辑。

普通技能参考[武将能力与效果](https://app.famitsu.com/20130219_131331/)、[新增武将资料](https://app.famitsu.com/20130502_160720/)、[武者修行](https://app.famitsu.com/20130426_158310/)及[玩家整理的探索技能表](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)。按效果对应的 18 个类型使用资料名，另 9 个类型的资料例名仅保留在管理接口中，图鉴以具体技能名称为准。类型对应关系为资料推定，未确认的名称继续使用功能描述。技能类型索引 0–6、8–14、20–22、24、26、27、30 的说明按上述攻略概述，其他说明为资料推定，均非原服原文。2000、2001 分别对应索引 55、56。已有自定义文案不自动重写。

技能图鉴和必杀图鉴在右侧编辑名称、说明和效果。必杀效果参数与必杀图标选择分开展示。切换记录或翻页前等待保存。每条技能或必杀都独立持有同 ID 的效果，修改后使用该记录的武将同步生效。

玩家页面可编辑已初始化的首页名称和设置、统帅经验/士气/斗志、显示及通知偏好、食堂饱腹度和倒计时标志，以及已有邮件的主题、正文、UTC 接收时间、HTML 和已读标志。未领取附件金额可改；已领取附件和发放凭据不可重置，避免重复奖励。更改经验会校验对应资源上限，不发等级奖励。未初始化的业务状态明确显示未初始化，不补造存档。邮件仅限编辑已有记录。内部抽卡发放凭据不在后台展开，不改已发库存。

玩家角色实例可分页浏览、修改等级、累计经验、收藏、新获得标记、觉醒数值及加护槽状态；实例归属和编号不可改。单独改等级会按当前本地经验公式对齐经验，单独改经验会推导等级，同时改两项须一致，严格遵守角色现有 `em_maxlv`。后台编辑不扣材料、不发奖励。游戏内强化、觉醒合成和加护合成则在同一事务中扣钱、消耗材料并保存实例。

觉醒合成支持同角色素材，以及按客户端协议配置的通用狸素材：定义库 `character_synthesis_rules` 中的 `awakening_materials` 为每种已有角色保存角色 ID 和星级上限；空列表表示未配置通用素材。规则可通过数据库领域接口读取和保存，当前后台没有规则编辑页面。该列表同时发送给客户端并由服务器校验；其中 `rarity` 是原版客户端协议字段名，表示星级上限，客户端将目标角色的协议字段 `rarity_id`（星级定义 ID）大于 100 时减去 100 后与上限比较。客户端还将角色 ID 200000–299999 识别为专用素材，其目标 ID 是素材 ID 减 200000；目标换算星级定义 ID 不能超过 9999。素材仍须是玩家实际拥有、未被保护的独立实例。通用名单、星级上限和现有本地角色与原版狸的对应关系尚未证实，不提供虚构默认映射；专用素材也须先有对应角色定义和持有实例。

加护槽上限由后台逐武将设置，可填整数 0、1、2，留空默认为 0。图鉴详情按武将定义的 em_grace_max 排版，保存时同步更新该字段和合成上限。已开槽数量属于各玩家实例，不可超过已配置上限；对于资格尚未配置但已有槽位的实例，读取时保留槽位且不允许继续开槽。强化和觉醒数值是定义库中的自建规则，并非原服数据；修改配置后客户端须重新读取等级数据。

已有编队可选择已持有实例、修改五个槽位及当前队伍。同队实例不可重复，当前队伍至少有一个角色。一次保存可原子修改多队，归属、五槽、版本冲突或选队校验失败时全部回滚。教程进度按既有规则只前进，已读提示位只增不减；选择 9 完成时须确认且仍由全局周期保存，不会触发奖励或修改历史幂等凭据。

- **道具图鉴**采用项目规则。用户库的独立表初始为空，支持按 ID 或名称搜索并修改已有记录，手动保存并检查版本。库存的道具 ID 和使用类型都匹配时，列表及详情使用主表的名称、说明、分类和图标。已有存档即使未持有也能查询已配置的道具参数。此操作不会发放道具、修改数量、消耗规则或商店价格。
- **卡池管理**中每池直接维护一份名单。输入名称新建特赏池，或重建已删除的固定入口。选择卡池可编辑名称、说明、时间、开关，增删成员和修改权重。名单、权重和配置一起保存，清空时自动关闭关联入口。特赏编号递增且删除后不复用。删除固定入口后可重新创建。已完成的抽取凭据保留。
- [指南候选名单](GUIDE_030.md)仅在首次创建卡池时核验。完整名单的武将与星级均匹配才写入。初始等权，启用范围见[首启名单](SHOP_LIVE.md)。重启不会重新填入清空或删除的池。
- 后台 `/admin/api/gacha-kinds` 列出、创建或删除卡池。`/admin/api/gacha-pools` 用 `kind` 读取名单，提交 `kind`、`revision` 和 `entries` 保存，普通常驻单抽与十连共享名单版本。每种卡池通过 `/admin/api/gacha-config` 独立维护开关、标题、说明与开放时间，使用相同的 kind 参数。项目规则按 UTC 秒判断，包含 starts_at，不含 ends_at，任一边界为空表示该端无限制，默认不限时。关闭开关后不会按计划开放。到期即视为禁用，后台和抽取接口按服务端时间判定，无需定时写库。重新开放需更新或清空结束时间并启用。后台使用 UTC。旧版开关及库存限制不再生效。好友、阶梯和活动箱面板读取各自文案，首领和普通订单没有对应文案字段，仅供后台识别。关闭期间拒绝新抽取、下单和重置，成功重试仍返回原结果。

以下为正式通用抽取入口。卡池生效时段和名单在服务端复查，未核实原服概率。

| 接口 | gacha_id 与 kind | 行为 |
| --- | --- | --- |
| request_friend_gacha | 1 friend | `use_item=0`、`app_time=-1`，`num=1` 或 `10`。单抽 100 友情点、十连 1000 点，默认 UTC 每日首次单抽免费 |
| request_campaign_gacha | 24、999997 black | 单抽、十连分别按 1 张、10 张黑卷结算。默认无免费次数。 |
| request_friend_gacha | 3、5、28、30 | 使用召集令或战国绘卷，按页签分别发放 1、11、3、11 人。免费订单走独立的建单和确认接口 |
| request_campaign_gacha | 16/999999、17/999998、25 | 金卷单抽或十连、银卷单抽或十连、神符单抽 |
| request_campaign_gacha | 32/999996、33/999995 | 箱与两类幻玉共用前一组，当前只启用强敌幻玉。后一组为独立排期的限定友情 |
| request_stepup_gacha | 已开放的阶梯组 | 消耗召集令并更新组内进度。券与免费订单共用三步，依次附赠铜、银、金钥匙各 1 把 |

[首领召唤](#首领召唤)走独立入口。具体物品和次数见[抽取与商店](SHOP_LIVE.md)。普通订单按本服免费交付。真实付费未接入。

- **玩家管理 → 好友**按玩家存档 ID 操作。选择玩家后可查看好友、容量、收到和发出的申请。好友卡池仍由卡池管理维护。

以上玩家存档、编队、教程及本地抽卡配置均在保存成功后的下一次游戏业务读取生效，不需重启；武将和技能管理会同步刷新服务内定义。修改单一资源不会重置另一项的计时。定义库与模板同版时重启保留后台编辑。原版卡池/概率、普通技能其他类型的具体参数、合成数值和特殊素材资格仍不完整；教程奖励、抽卡发放、邮件领取等内部历史/幂等凭据不开放编辑，也不在后台展开。

后台全局每 5 秒检查修改并自动保存，无变更不请求；状态栏显示保存结果，失败后保留修改并重试。不同页面修改同一记录会检查版本或原值，冲突时显示错误而不覆盖；解决冲突前不会切换页面。关闭或刷新页面前，如有未保存修改，浏览器会提示，但强制关闭不能保证数据落盘。武将与玩家角色实例只支持逐条编辑。

### 武将图鉴与模型资源

原版只有武将图鉴。妖魔讨伐是战斗玩法。客户端 v63000 的 GameCockpit.EnemyLoad 在 0x7B6AEC、0x7B6AF8 读取 BattleSlot.param.model_id，在 0x7B6CAC 调用 GetLCharaFilePath。这条路径只读取大立绘，无法据此判定具体关卡、镜像关系或武将的获取途径。

- 模型资源库只提供预览和关联查询。基础模型、觉醒模型和换装模型均可跳转到对应武将，附属图不单独进入图鉴。选择「补制头像」可查看已登记的补制头像，包括之前启动时生成的文件，也可查询 `GET /admin/api/atlas?kind=models&filter=generated`。条目的 `generated_avatar` 表示头像来源。
- 项目规则要求配置了资源目录的服务同时有可用的立绘和头像。缺图且补制失败的武将仍保留定义，暂不进入公开图鉴和后续抽取。未配置资源目录时按武将定义判断。
- 妖魔讨伐沿用待核实选敌规则。新讨伐从可用武将中选取对手，按讨伐等级设置生命、攻击和防御。协战和重试沿用创建时的武将参数，战斗不会自动授予或发现该武将。

图鉴采用项目规则。`got_flag` 表示当前仍有至少一个角色实例，包含仓库中的实例。入库会减少普通背包计数，但不改变持有状态。`find_flag` 根据当前持有和持久化的抽取、发放记录判断，出售或消耗最后一个实例后仍保留发现状态。图鉴仅列出该存档已发现的公开武将。

武将 ID、模型资源 ID 和图鉴 ID 相互独立。后台可编辑图鉴 ID，编号在所有角色中唯一。图鉴显示取决于玩家的发现记录，武将身份表没有单独的显示开关。

服务从 `game/assets/resource` 和两份资源清单按武将定义的 `model_id` 查找 `UI/img_character/texture_char/No_<model_id>.assetbundle` 和 `UI/img_character_s/texture_char_s/S_No_<model_id>.assetbundle`。替换资源或清单后须重启。

**小头像补制**采用项目规则。v63000 资源有 128 个模型缺少小头像。[取景表](../src/game/admin/avatars.py)逐一记录主体中心和直径，坐标以 144 × 144 的立绘预览为准。启动时，服务只为表内已登记立绘、缺少头像且头像未禁用的模型生成文件。首次补图时需对头像目录有写权限。

每个模型生成一个独立的 `game/assets/resource/UI/img_character_s/texture_char_s/S_No_<model_id>.assetbundle`。受限进程将同模型立绘裁成 128 × 128 透明圆形贴图，封装为 `CAB-S_No_<model_id>` 和 `S_No_<model_id>` 纹理。重新解码并核对尺寸后才写入，已有文件不会被覆盖。客户端下载和后台预览读取同一个文件，补制包只按需下载。目录中的 `.generated-avatars.json` 记录文件摘要，用于重启后识别补制来源，不对外发布。

重启会复用已有包。若找到原版头像，替换对应文件后重启，文件摘要变化时自动取消补制标记。若需重制，移走对应补制包后重启。立绘来自部署者提供的资源，仓库只保存处理代码和取景参数，不附带图像或再分发授权。

[补录资料](../src/game/character_sources.json)（portrait_matches）与取景分开管理。后台武将的「来源依据」展示参照形态、资料链接和暂称。原版具体获取途径和缺失头像构图尚未确认。武将、模型和图鉴编号分别核对，同形态对照不合并图鉴号或库存。

普通 UnityFS 不需要 metadata。type-7 启动时优先选择 `runtime\preview-global-metadata.dat`，不存在时直接使用 `game\assets\resource\il2cpp\Metadata\global-metadata.dat`，无需复制。服务校验已知版本及所需 header，不修改或分发该文件；缺失或版本不符会分别提示。旧 `runtime\preview-metadata-path.txt` 不再使用。只支持可由当前 UnityPy 解码、未外置流式数据且尺寸受限的纹理；并非所有 bundle 都受支持。解码在服务启动时预热的常驻受限进程中执行，不再为每个请求新建子进程；进程内存上限仍为 512 MiB，单请求超时 20 秒，超时或异常会终止该进程并在后续请求重建；无法启用操作系统内存限制时拒绝解码。所有预览均按需从文件解码。成功的预览图与通过校验的 metadata header 会按路径、大小及纳秒级修改/变更时间缓存在服务进程内存中（预览图最多 64 MiB、64 项，header 最多 8 项）；源文件或 metadata 变化后自动失效，失败结果不缓存，服务重启即清空。

必杀图鉴仅对 `em_geo` 为 1–20 的必杀展示对应类型图标（属性 0 示例），普通技能没有已确认的图标映射。

必杀图标与角色 bundle 是不同素材：仍需单独提供已核验的 `game\assets\resource\GameObject\UI_common_2.prefab` 和 `game\assets\resource\Texture2D\UI_common_2.png`，后台固定从发布包内 `game/assets/resource` 读取，无需额外配置；不读取外部图集目录配置。类型 0–19 使用已核验的图集矩形并按角色属性乘色；无法确认已有资源目录中有可替代的图集。后台武将属性图标复用同一份已核验 prefab 与图集，原样裁取 `mark_honoo`、`mark_koori`、`mark_arashi`、`mark_sei`、`mark_ma` 对应属性 0–4，不额外需要其他文件；缺失或校验失败时返回明确错误，不替代为伪造图标。预览依赖包含在 `requirements.txt`。

错误响应会额外记录 `HTTP error details=...`，包括处理器、状态及可安全输出的异常原因；无法确认不含私密数据的异常消息会被隐藏。数据库错误只记录脱敏信息。教程剧情错误还记录数字查找键，编队克隆失败记录字段路径和类型，无需启用完整诊断。部分底层接口只返回失败或空值，日志只能报告相应操作结果或可能原因，不能断定更细的根因。`request_mypage.php` 返回 409 时，查看其中的 `reason_code`；先核实状态，不要删除存档、补发角色或免费补满资源。需要求助时只提供运行提交号及检查过的错误详情，不要提供完整 HTTP 查询、诊断文件或数据库。库存实例的校验规则见[架构说明](ARCHITECTURE.md)。

### 隔离测试与离线导入

正式启动、研究工具和服务端回归均使用 MySQL 8。

角色实例的身份、等级和经验使用独立字段；未知扩展、技能、加护及抽卡幂等结果保存在有序、带类型的关联记录中，不存储 JSON 文本。协议仍使用原有 JSON。

数据库操作按领域位于 `database` 包，SQL 位于独立语句文件。合成在锁定定义和用户数据的事务内校验资格、扣除材料及货币并更新实例，不依赖同时写入两个数据库。定义规则可用 `database.definitions.read_rules` 和 `save_rules` 操作，必须保留已有设置并进行校验。

`characters`、`character_models`、`character_parameters`、`character_skills` 分别保存武将身份、模型、数值和技能槽，`skills`、`skill_effects`、`skill_types` 保存普通技能，`specials`、`special_effects`、`special_types` 保存必杀，`stars` 保存星级定义。定义库内部统一用 `star_id` 引用星级定义；客户端协议字段 `rarity_id`、`rarityList` 等保持原版名称与序列化形状，其值表示星级定义 ID。角色技能槽引用技能记录，响应仍展开为客户端需要的完整对象；选择新类型时还需提供具体技能记录及必要参数。

后台在武将初始值或必杀图鉴的效果区中点“浏览资源”，按模型 ID 或网络值筛选，点编号预览，再点“使用”进入原有 5 秒保存队列。只更新数据库，不修改资源包。未被武将使用的登记模型、缺少立绘或头像的模型在武将页仅可预览；必杀选择写入当前记录的 `em_geo`，不改图标参数、特效参数或武将单独覆盖。普通技能没有已核实的图片映射。

`GET /admin/api/resources?kind=model&q=12&page=1` 每页 20 项，`kind=special` 返回必杀网络值。模型图片使用 `/admin/api/resources/model/{id}/portrait` 或 `avatar`，仅解码预览清单已登记的对应文件。

技能效果图鉴按客户端类型索引展示，网络值等于索引加一。类型名称和说明仅用于管理端，首次编辑后保存在定义库 skill_type_labels 表。技能图鉴管理具体名称、等级、说明、所属类型和本级独立参数。等级沿用名称末尾 LV 数字，修改后缀不会重算倍率。两页按类型和技能编号互相定位，切换前等待保存完成。必杀图鉴仍在同一页编辑文案和效果。模板和模拟库直接保存日文名称及说明，觉醒阶段不追加名称后缀。只有名称和说明均为默认值的必杀才在下发时随武将图形和属性调整。必杀按 em_geo 显示日文名，属性写在说明中。前 15 种写法参考[ファミ通App 必杀技攻略](https://app.famitsu.com/20130214_128894/)，例如 GOKURAKUGEKI 对应「極楽激」。第 18、19 种据[官方海报](https://www.racjin.co.jp/pazani/chara/Omaneko/omaneko_gacha_br_pure.png)记为「空斬激」「海斬激」。第 16、17、20 种仍用待核实片假名读音。后台可按日文名或原枚举名搜索。管理端仍保留原始文本供编辑。自定义名称或说明后请自行同步效果说明。

客户端 GamePuzzle.CheckSpecialType 基础分支与图集对应 20 种图形，GameDamageData 的 _specialAttackDamageRate 有 20 项基础系数。武将页按图形和属性显示 EmSpatid（类型索引 × 5 + 属性索引 + 1）。该编号不能替代 em_geo 或特效编号。常规必杀由总大将、助战按颜色与形状发动全体攻击。扩展条件、觉醒修正和最终伤害由客户端计算，服务端不重复扣血。

### 独立技能模拟库

测试用 `game.skill_simulation.generate` 在隔离 MySQL 事务内构建模拟技能目录，返回内存数据后回滚，不进入发布包。

待核实方案按角色 ID 升序，从 0 开始的序号对 127 取余作为基础技能索引，副技能向后偏移 37 种循环选取。等级 1、5、10 切换副技能的三个档位，同一时刻最多两槽。模拟强化倍率依次为 1.10、1.15、1.20、1.30，减伤倍率为 0.90、0.85、0.80、0.70，概率样例为 10%、15%、20%、30%。开关类能力不叠加额外倍率。技能说明标出模拟触发时机，实际战斗由客户端判定，不能据此推断原服数值或所有玩法已开放。

原版客户端 GameDirector.getAbilityParam（RVA 0x78B7AC）从玩家 StockChara.skill 按位置读取，受出战状态、列表长度和 isGameBattleSkillLimit 限制，10000 跳过。角色详情（0x66B34C）将 awake_param.lv 依次与 awake_skill_3、2、1 比较，达到门槛时显示对应的第 4、3、2 槽。战斗触发与伤害仍由客户端执行。

待核实组装规则保留首槽，追加达到门槛的最高一槽。常时和三个觉醒技能分别保存。门槛只由 `src/game/awakening_rules.json` 在运行时提供，按图鉴或模型及技能名匹配，不写入定义库、库存或抽取记录。未列明门槛时照常记录技能，不自动激活。库存与编队按实例等级和当前定义生成列表，合成响应即时更新。尚无原服主表确认每个武将的参数、门槛、awake_skill_change 的替换规则和 sp_up 成长曲线，保留原字段。

普通技能预设均为待核实数值。索引 73、74 的倍率区间使用 ci/countup 和 cf/bossget（0x7A2178、0x7A21FC），74 按连锁属性数插值并限幅。106、107 使用 ci/dropbox 和 cf/bossget（0x7A2A84、0x7A2B1C），分别检查回复块数和玩家、助战等级。103 按 ci 指定的 EmSpatid 统计消除次数，命中时按次数连乘 cf（0x7A2A24）。以上字段省略 em_cnat_ 前缀。

待核实结算取当前队伍已持有且未入库武将的生效技能，同类仅取最高值。演习、活动和妖魔战的基础金钱使用索引 9 的 em_cnat_dropbox 或 42 的 em_cnat_cf，经验使用 20 的 em_cnat_cf，演习首领获取率使用 12 的 em_cnat_bossget。倍率仅在大于 1 且不超过 10 时生效，按万分比保存，奖励向下取整，概率最高为 1。首次生成战斗序列时固定加成，旧战斗沿用原值。妖魔战积分里程碑奖励不参与加成。探索按生效技能设置毒床和熔岩床减伤、遇敌与回复参数、开门提示。索引 108 在步数耗尽并消耗 BP 补充时按 em_cnat_ci 额外提供最多 6 步。当前测试地图无实际地形伤害。其他技能的预设值、日文名与武将搭配均为待核实数据，部分类型只有基础参数，尚未验证所有触发条件或实现所有玩法奖励。

普通技能类型索引为 0–126，必杀类型索引为 0–19；网络字段 `em_cnattypeid` 和 `em_geo` 分别为对应索引加一。普通技能网络值 10000 是客户端无技能特殊值，不是可选类型。模板默认的普通技能使用索引 55 和 56，分配及参数均为自建。后台修改普通技能效果时也会拒绝不在上述有效类型或特殊值范围内的 `em_cnattypeid`。

早期模板为 7547 个角色按项目规则配招。四个普通槽只用已具备完整安全参数的索引 55/56，必杀按稳定角色 ID 的余数分配全部 20 种类型（`em_geo = id % 20 + 1`）。此后[初选、掉落武将](GROWTH_LIVE.md)及[友情和黑卷候选](FRIEND_DRAW_LIVE.md)已按可核实资料更新。其余自建配招仍未得到原版映射证实。后台可独立修改所有槽；三个额外必杀协议整数与类型分开持久保存，其原版含义和有效组合仍未确认，保留的旧整数不代表原版参数。初始化模板已清除不存在于客户端提取类型中的旧占位记录（`em_cnattypeid=0` 的 `Default skill` 与 `em_geo=100` 的 `Default special` 及其效果），不保留无效索引或孤立引用；正常启动也不再输出临时定义或越界技能索引提示。

在仓库根目录打开 PowerShell，设置 `$env:PYTHONPATH="src;."`，运行 `python -m unittest discover -s tests -t . -v` 执行服务端常规回归。

角色、教程映射和可选赠礼定义的配置入口及已知限制见[架构说明](ARCHITECTURE.md)。

教程剧情角色 32000 的默认名称为「チュート丸」，依据是教程对白中的自我介绍。按项目规则，剧情查询保留该角色的名称和星级，按当前玩家存档中的初始武将读取立绘模型。响应不改写共享剧情定义。名称、模型和星级独立保存在定义库的 `story_characters` 表中，不加入角色持有或图鉴。模型必须存在于角色定义库中。
