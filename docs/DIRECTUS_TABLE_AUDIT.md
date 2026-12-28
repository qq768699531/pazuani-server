# Directus 同库管理逐表审查

基线为 main 的 ece350a 和 Directus 12.8.0。用户已选同库方案 A，目标库为 `pazuani`。这是迁移前的设计审查。道具、技能类型、技能和必杀的实际部署及验收见 [管理门户](SERVER.md#管理门户)。管理方式是建议，校验列列出迁移时应保持的约束和访问边界，不代表每张表已有后台写接口。

## 审查结果

按 [MySQL 表集合](../src/database/mysql_store.py) 的 PLAYER_TABLES 和 [定义表](../src/database/mysql_definitions.py) 顺序核对，共 62 + 33 = 95 张。点击表名可定位建表语句。编号仅用于本次审查。

|管理方式|单主键|联合主键|合计|允许的入口|
|---|---:|---:|---:|---|
|表单|6|0|6|优先用原生字段和表单，限指定字段。先接通版本校验与保存，再开写权限|
|业务操作|25|8|33|原生列表、关联选择、操作表单能用则用，Python 执行完整命令，业务表禁直接增删改|
|只读|16|12|28|按角色开放查询，敏感数据只提供脱敏摘要，禁止写入|
|隐藏|23|5|28|业务角色无集合权限，不展示、不导出、不配置关联穿透|
|总计|70|25|95|当前没有可无条件放开 CRUD 的游戏表|

[Directus 集合限制](https://directus.com/docs/guides/data-model/collections)包含联合主键。武将加成和登录奖励已按用户要求改为自增主键，原键保留唯一约束。其余 25 张联合主键表保留原键。8 张业务操作表按所属对象成组提交，12 张查询表经现有或新增的受限只读接口展示，5 张隐藏表无需映射。不要让 Studio 把联合键的第一列当成唯一键。仅为展示不改表，不依赖跨库视图。单主键也要验证字符键、BIGINT 精度、类型和缺省值，尤其是玩家 ID、统帅经验和武将生命值。

### 缓存与生效范围

|标记|保留机制与验收重点|
|---|---|
|库|按请求或事务读库，提交后重读相关玩家分区、列表或道具。不为这些表增加全局图鉴刷新。玩家资产和凭据不使用共享响应缓存|
|组|按业务组加载一致快照，保留原锁、版本和事务边界。提交后重取受影响组及依赖的选项，检查生效时间和抽取资格，不能逐行发布|
|将|[管理路由](../src/game/admin/routes.py) 经 [atlas.edit](../src/game/admin/atlas.py) 在 admin_lock 内提交后切换目录。基础编辑更新列表与目标详情，统计仅目标详情，初值改模型时也更新列表。按实际命令选择范围|
|技|技能与必杀文本、效果可能被多个武将共享。完整重解析后发布目录，更新全局详情版本，不只刷新当前武将|
|标|技能类型文案在管理锁内保存并调用 atlas.changed 更新详情版本，不替换枚举或效果，不需重建武将目录|
|启|[启动时加载](../src/game/launcher.py) 的教程、剧情角色、剧情礼物。未实现一致热更新前只随受控发布重载，不能承诺 SQL 更新即时生效|
|规|规则或来源资料不开放在线写。区分按事务读的规则、代码常量和启动依赖，变更时整套复核、重新加载相关消费者，不假设有统一缓存|
|剧|[剧情存储](../src/database/story_store.py) 读取基础数据和覆盖层，提交后重读新 revision。保留[脚本解析与资源重写](../src/game/admin/stories.py)按输入内容缓存，验证修改后的脚本及预览|

[图像清单](../src/game/admin/image_versions.py) 在目录对象切换后按需重建角色到模型的映射。素材摘要来自预览资源，替换文件另行刷新，不能只改角色版本。发放时的星级校验只在当前事务共享锁下复用，提交或回滚即清空。Directus 的 API 缓存和修订历史均不能代替这两套机制。


## 玩家、抽取历史与库存

|序号|表与建表依据|主键|管理|缓存|校验及边界|
|---:|---|---|---|---|---|
|1|[player_preferences](../src/database/statements.sql#L8)|`user_id`|表单|库|通知与觉醒图开关仅收布尔值，保留分区版本和已初始化检查|
|2|[player_wallets](../src/database/statements.sql#L28)|`user_id`|业务操作|库|金币、魂玉同时核旧余额，非负且小于 2³¹，和道具变更同事务|
|3|[player_recovery](../src/database/statements.sql#L36)|`user_id`|业务操作|库|士气和 BP 随统帅经验一起核上限、恢复间隔与时间锚点|
|4|[gacha_draws](../src/database/statements.sql#L59)|`id`|只读|库|抽取凭据按玩家和请求去重，保留原请求号、次数，限制凭据展示|
|5|[gacha_result_nodes](../src/database/statements.sql#L65)|`draw_id,node`|隐藏|库|结果树按抽取号、父子节点和类型完整回放，不随卡池重算|
|6|[boss_offer](../src/database/statements.sql#L85)|`id`|业务操作|组|首领召唤价格与 stock 随对应池配置一起核验，保留库存语义|
|7|[draw_pool_config](../src/database/statements.sql#L100)|`kind`|业务操作|组|已接入原生集合，只授予游戏管理员。入口、标题、开放期、共享面板冲突和名单版本整组核验，特赏增删走原命令|
|8|[daily_draw_limits](../src/database/statements.sql#L111)|`kind`|业务操作|组|每日免费单抽次数随池保存，区分免费额度和友情点，不能改历史消耗|
|9|[character_settings](../src/database/statements.sql#L158)|`user_id,char_id`|只读|库|按玩家及武将展示自动出售、觉醒和高清标志，不代替单实例属性|
|10|[draw_serials](../src/database/statements.sql#L192)|`user_id,char_id`|隐藏|库|同玩家同武将的实例流水分配，禁止倒退或复用已分配编号|
|11|[character_encounters](../src/database/statements.sql#L210)|`user_id,char_id`|只读|库|历史发现与在库分离，消耗后保留发现，查看不补写|
|12|[evolution_items](../src/database/statements.sql#L229)|`user_id,evo_item_id`|只读|库|素材数量、类别、图标和来源一致，发放时核对库存元数据|
|13|[story_gift_claims](../src/database/statements.sql#L242)|`user_id,adv_part_id,event_type,gift_id`|只读|库|四列领取键与礼包内容摘要绑定，禁止删除凭据触发重领|
|14|[mail_rewards](../src/database/statements.sql#L299)|`user_id,uid`|业务操作|库|邮件与附件联查，只有未领取附件允许改金额，禁止重置领取位。道具编号关联 item_master.item_id，与数量一同只读，见[附件说明](MAIL_LIVE.md)|
|15|[restaurant_state](../src/database/statements.sql#L334)|`user_id`|业务操作|库|饱腹度须有限且在 0–1，计时开关及修改时间交餐厅逻辑处理|
|16|[stored_characters](../src/database/statements.sql#L388)|`user_id,char_id,serial_no`|只读|库|仓库位置必须关联持有实例，出入库需核容量和编队引用|
|17|[character_instances](../src/database/statements.sql#L394)|`user_id,char_id,serial_no`|业务操作|库|已持有实例按原版本编辑，批内去重，等级、经验、觉醒、加护等按定义核验|
|18|[character_instance_nodes](../src/database/statements.sql#L402)|`user_id,char_id,serial_no,node`|隐藏|库|与实例头同步写入，核节点类型、父子关系和完整性|
|19|[character_inventory_initializations](../src/database/statements.sql#L413)|`user_id`|隐藏|库|库存初始化标志防止重复初始化，不能手工翻转|
|20|[character_formation](../src/database/statements.sql#L416)|`user_id`|业务操作|库|当前编队须存在且含持有实例，与槽位同版本保存|
|21|[character_formation_tables](../src/database/statements.sql#L420)|`user_id,tbl_id`|业务操作|库|只改已有队伍，整套核归属和版本|
|22|[character_formation_slots](../src/database/statements.sql#L425)|`user_id,tbl_id,position`|业务操作|库|每队五槽，核位置、归属与实例引用，和当前队伍一起提交|

## 存档、社交与教程

|序号|表与建表依据|主键|管理|缓存|校验及边界|
|---:|---|---|---|---|---|
|23|[player_saves](../src/database/statements.sql#L569)|`user_id`|只读|库|已接入 Directus 玩家分栏，游戏管理员只读两列，禁止直接写存档，分区操作走游戏服务|
|24|[pending_friend_requests](../src/database/statements.sql#L573)|`recipient_id,sender_id`|只读|库|好友申请按收发双方查询，处理时须核申请方向与双方关系|
|25|[friendships](../src/database/statements.sql#L580)|`first_id,second_id`|只读|库|按成对关系查询，保留双方关联和建立时间，禁止单边写入|
|26|[battle_nodes](../src/database/statements.sql#L587)|`user_id,slot,node`|隐藏|库|战斗快照按玩家、槽和节点重建，不提供修改结算的入口|
|27|[activity_progress](../src/database/statements.sql#L613)|`user_id,metric`|只读|库|只展示已记录指标，不开放手工推进或发奖|
|28|[activity_gifts](../src/database/statements.sql#L640)|`uid`|只读|库|发送者、接收者、日期及领取状态一起追溯，防止重复领取|
|29|[local_orders](../src/database/statements.sql#L664)|`receipt`|只读|库|只供受限审计，收据与请求幂等键脱敏，禁止补单或重放|
|30|[training_runs](../src/database/statements.sql#L728)|`user_id`|隐藏|库|运行标识和通关计数随玩法事务推进，未核实结算保持关闭|
|31|[builtin_helpers](../src/database/statements.sql#L748)|`user_id`|隐藏|库|内置助战身份由初始化流程维护，不赋予普通玩家|
|32|[friend_ids](../src/database/statements.sql#L760)|`user_id`|只读|库|公开好友号与账号唯一映射，禁止手工换绑|
|33|[tutorial_pending](../src/database/statements.sql#L841)|`user_id`|业务操作|库|教程只能向前推进，与完成标记互斥，核版本|
|34|[tutorial_completed](../src/database/statements.sql#L845)|`user_id`|业务操作|库|首次完成须显式确认，原子更新待完成状态，不允许回退|
|35|[tutorial_topics](../src/database/statements.sql#L848)|`user_id`|业务操作|库|32 位提示掩码只增位，与教程进度同版本|
|36|[story_played](../src/database/statements.sql#L852)|`user_id,adv_part_id,event_type`|只读|库|按玩家、剧情和事件核已播放状态，不直接改解锁条件|
|37|[player_items](../src/database/statements.sql#L857)|`user_id,item_id`|业务操作|库|只改已存在数量，逐项核旧值、批内去重、非负 31 位，不改使用类型|
|38|[tutorial_bp](../src/database/statements.sql#L867)|`user_id`|隐藏|库|教程 BP 剩余与消耗同步记账，避免重复扣除|
|39|[tutorial_boss_results](../src/database/statements.sql#L872)|`user_id`|隐藏|库|伤害、倍率及剩余 BP 保留原结果，与资源使用记录一致|
|40|[player_mail](../src/database/statements.sql#L878)|`user_id,uid`|业务操作|库|核邮件归属、版本、文本、时间和标志，附件随同提交|
|41|[tutorial_mission_battles](../src/database/statements.sql#L887)|`user_id`|隐藏|库|教程战斗统计与敌人明细成组，不能人工制造完成条件|
|42|[tutorial_mission_enemies](../src/database/statements.sql#L901)|`user_id,position`|隐藏|库|敌人按玩家和位置归属战斗记录，禁止独立增删|

## 道具、账号与运营

|序号|表与建表依据|主键|管理|缓存|校验及边界|
|---:|---|---|---|---|---|
|43|[item_master](../src/database/statements.sql#L951)|`item_id`|表单|库|道具 ID 和使用类型固定，名称非空且最多 128 字、说明最多 2048 字，拒绝 NUL，类别和图标为非负 31 位，核原行摘要|
|44|[starter_selections](../src/database/statements.sql#L1040)|`user_id`|只读|库|初选须对应教程选项，与初始发放和玩家进度一致|
|45|[commander_experience](../src/database/statements.sql#L1044)|`user_id`|业务操作|库|经验合法且可映射到等级，与恢复上限、锚点一起重算|
|46|[player_home_settings](../src/database/statements.sql#L1051)|`user_id`|表单|库|显示名与首页字段走原校验，保留关联状态和分区版本，勿直接覆盖其他来源|
|47|[chara_boost_revision](../src/database/statements.sql#L1062)|`id`|隐藏|组|加成单例版本加锁，整组保存成功才递增，包括清空|
|48|[chara_boost](../src/database/statements.sql#L1068)|`id`|业务操作|组|原生集合，武将与起始时间唯一。核武将可用性、倍率、关卡标志和起止时间，同武将区间不重叠，按当前时刻查询|
|49|[account_deletions](../src/database/statements.sql#L1113)|`user_id`|业务操作|库|只提供带原版本的撤销注销操作，核申请及期限，不直接删除账号|
|50|[mobage_devices](../src/database/statements.sql#L1118)|`device_id`|隐藏|库|设备绑定与会话标识仅认证流程使用，禁止浏览、导出和修订|
|51|[mobage_accounts](../src/database/statements.sql#L1125)|`user_id`|隐藏|库|账号身份仅由账号生命周期维护，不映射为 Directus 用户|
|52|[account_display_names](../src/database/statements.sql#L1143)|`user_id`|只读|库|账号显示名与玩家首页分开，限制可见范围，不开放直接改名|
|53|[tutorial_resource_uses](../src/database/statements.sql#L1170)|`user_id`|隐藏|库|教程资源消耗及伤害快照与结算绑定，防重复处理|
|54|[home_state_migrations](../src/database/statements.sql#L1188)|`user_id`|隐藏|库|快照摘要仅内部使用，不增加旧档兼容或人工迁移|
|55|[admin_mail_drafts](../src/database/statements.sql#L1342)|`user_id`|隐藏|库|草稿版本、正文和金额不等于已发邮件，不新增发送入口|
|56|[draw_rosters](../src/database/statements.sql#L1350)|`kind`|隐藏|组|按池锁定并比较名单版本，不允许单改 revision|
|57|[draw_members](../src/database/statements.sql#L1354)|`kind,char_id`|业务操作|组|同池去重、核资格与顺序，权重 1–1000000，遵守仅名单池限制，抽取时再过滤|
|58|[login_rewards](../src/database/statements.sql#L1407)|`id`|业务操作|组|原生集合，月份与登录次数唯一。YYYY-MM 按实际天数配置完整月或清空，核奖励类型、数量及整月版本|
|59|[gift_revision](../src/database/statements.sql#L1428)|`id`|隐藏|组|礼包整组版本仅由保存事务更新，冲突整组拒绝|
|60|[gift_materials](../src/database/statements.sql#L1433)|`id`|业务操作|组|素材 ID、类别、图标、价格及名称须与既有库存一致，随礼包保存|
|61|[gift_campaigns](../src/database/statements.sql#L1439)|`id`|业务操作|组|原生集合，活动编号、类型、顺序、时间和回归天数一起校验，保留 UTC 登录日期口径|
|62|[gift_rewards](../src/database/statements.sql#L1446)|`campaign,ordinal`|业务操作|组|核顺序、类型、数量、资源引用、武将正图鉴号和等级，保留整包延期、溢出邮件与领取去重|

## 规则、武将与基础定义

|序号|表与建表依据|主键|管理|缓存|校验及边界|
|---:|---|---|---|---|---|
|63|[boss_combat_rules](../src/database/mysql_definitions.sql#L1)|`path`|隐藏|规|首领战规则按路径解码整套验证，禁止单行调整伤害或启用结算|
|64|[character_grace_capabilities](../src/database/mysql_definitions.sql#L5)|`char_id`|业务操作|将|上限缺省或 0–2，降低前核已有实例加护槽，同步参数|
|65|[character_initial_values](../src/database/mysql_definitions.sql#L8)|`path`|隐藏|规|全局初始等级和经验必须成对且等级非零，区别于单武将初值|
|66|[character_parameters](../src/database/mysql_definitions.sql#L17)|`id`|业务操作|将|武将属性入口按完整武将版本核数值范围、觉醒上限、属性和礼包等级|
|67|[character_progression_rules](../src/database/mysql_definitions.sql#L67)|`path`|隐藏|规|等级曲线和经验阈值须整套验证，核库存及奖励引用|
|68|[character_special_overrides](../src/database/mysql_definitions.sql#L71)|`id`|业务操作|将|按武将核必杀类型、属性、图标和效果覆盖，与参数一起发布|
|69|[character_synthesis_rules](../src/database/mysql_definitions.sql#L77)|`path`|隐藏|规|合成规则完整解码校验，消耗和结果在玩法事务内复核|
|70|[characters](../src/database/mysql_definitions.sql#L81)|`id`|业务操作|将|武将图鉴卡片显示关联的基础头像，编辑名称、图鉴号与星级。四入口共享武将版本。核名称、图鉴号来源与礼包引用，持有含仓库时禁改星级，换模型须核资源、玩家、抽取及剧情引用，不开放显示开关|
|71|[client_symbols](../src/database/mysql_definitions.sql#L86)|`enum_name,value`|只读|规|枚举名和值成对定位，保留协议符号，不允许任意新增取值|
|72|[commander_progression_rules](../src/database/mysql_definitions.sql#L91)|`path`|隐藏|规|统帅曲线须与经验、好友容量及士气上限联验|
|73|[economy_rules](../src/database/mysql_definitions.sql#L95)|`path`|隐藏|规|经济上限和货币规则整组核验，不允许用规则编辑代替资产操作|
|74|[gacha_config](../src/database/mysql_definitions.sql#L99)|`id`|只读|规|单例 ID 固定，核初始配置和容量，日常池编辑走 draw_pool_config|
|75|[home_menu_rules](../src/database/mysql_definitions.sql#L105)|`path`|隐藏|规|菜单项及条件按整套规则核对，不因可见而开放玩法|
|76|[monster_definitions](../src/database/mysql_definitions.sql#L109)|`id`|只读|规|模板、模型、战斗属性和启用位仅供核对，未确认玩法保持关闭|
|77|[recovery_rules](../src/database/mysql_definitions.sql#L122)|`path`|隐藏|规|上限、恢复间隔与统帅曲线联验，处理既有恢复锚点须经游戏逻辑|
|78|[resource_only_characters](../src/database/mysql_definitions.sql#L126)|`id`|隐藏|规|仅保留来源记录，运行时资源完整性由 atlas.publish 判定，换装关系按 character_models 保存|

## 技能、必杀与剧情

|序号|表与建表依据|主键|管理|缓存|校验及边界|
|---:|---|---|---|---|---|
|79|[skill_effects](../src/database/mysql_definitions.sql#L128)|`id`|业务操作|技|核整数范围、字段白名单、技能类型及效果版本，检查共享引用|
|80|[skill_types](../src/database/mysql_definitions.sql#L147)|`type_index`|只读|规|类型索引由定义维护，文案另走 skill_type_labels|
|81|[skills](../src/database/mysql_definitions.sql#L149)|`id`|表单|技|只改名称和描述，核原文、文本长度与 LV 重名，重解析完整目录，不改效果引用|
|82|[special_effects](../src/database/mysql_definitions.sql#L154)|`id`|业务操作|技|核必杀类型、属性和效果整数字段，保留共享效果版本校验|
|83|[special_types](../src/database/mysql_definitions.sql#L160)|`type_index`|只读|规|必杀类型索引仅供关联选择，不开放新增类型|
|84|[specials](../src/database/mysql_definitions.sql#L162)|`id`|表单|技|仅名称和描述，核原文、长度及控制字符，重解析目录，保留独立命名空间|
|85|[stars](../src/database/mysql_definitions.sql#L167)|`star_id`|只读|规|已接入只读集合，按 STAR_LEVELS 补齐缺失映射。武将改星级仍核持有者|
|86|[story_characters](../src/database/mysql_definitions.sql#L170)|`id`|只读|启|剧情角色与可玩武将分开，核模型、星级和剧情引用|
|87|[story_gift_definitions](../src/database/mysql_definitions.sql#L175)|`adv_part_id,event_type,id`|只读|启|按剧情、事件和礼物 ID 核素材定义及领取摘要，不更改历史发放|
|88|[tutorial_selections](../src/database/mysql_definitions.sql#L189)|`selection`|只读|启|初选映射须指向有效武将，与教程剧情及发放一致|
|89|[tutorial_stories](../src/database/mysql_definitions.sql#L192)|`selection,adv_part_id,area_id`|只读|启|按选项、篇章和区域核各事件引用，不能独立调整入口|
|90|[skill_type_labels](../src/database/mysql_definitions.sql#L200)|`type_index`|表单|标|限已有类型索引，核名称、描述和旧版本，仅经类型文案入口保存|
|91|[story_schedule](../src/database/mysql_definitions.sql#L202)|`part_id`|只读|剧|作为原生剧情列表和表单入口，按 position 读取基础篇章，编辑只写 story_edits，禁止直接修改前置关系和 JSON|
|92|[story_actors](../src/database/mysql_definitions.sql#L204)|`id`|只读|剧|基础角色按 ID 解析，仅在编辑层覆盖出场模型和星级|
|93|[story_edits](../src/database/mysql_definitions.sql#L206)|`id`|业务操作|剧|单例 ID 1，版本条件更新，核剧情图、前置不变、出场资源、星级、说话人及对白编译|
|94|[character_models](../src/database/mysql_definitions.sql#L12)|`id`|业务操作|将|武将模型入口保留原生卡片、单条模型表单和立绘预览布局。基础、觉醒和换装图片分别由明确模型生成文件关联。禁止修改派生列或绕过游戏服务操作|
|95|[character_skills](../src/database/mysql_definitions.sql#L60)|`id`|业务操作|将|武将技能入口编辑四个技能槽和本武将的必杀覆盖，按技能类型和存在性校验，共享必杀引用只读|

## 实施顺序与放行条件

1. **先解决同库边界。** 在临时 MySQL 8 上复制结构验证。分别核对空库、仅系统表、仅游戏表、共存、缺表和未知表。[初始化、补表与 verify](../src/database/mysql_store.py) 及 [备份和恢复工具](../tools/rds.py) 都按精确集合判断。按版本清单区分系统表和游戏表，保留未知表拒绝、游戏表 InnoDB 校验和 story_edits 单例检查。不要把系统表并入游戏初始化或种子比对。保留原 Directus 用户、角色、策略、扩展配置和上传文件，独立验证两类备份及恢复。先验证 Directus 在同库遇到联合键时的实际 introspection 行为。
2. **先开查询。** 游戏服务、Directus 运行账号和迁移账号分权。通过表级授权限制实际可访问的游戏表，验证 Directus 管理员也不能经通用接口写受保护表。业务角色禁 DDL。资料编辑只看资料，游戏管理员按需访问运营及玩家，访客仅走现有公开图鉴投影。同步检查 REST、GraphQL、批量操作、关系展开、导入导出和修订回滚。隐藏菜单不构成权限控制。
3. **用 [道具资料](../src/database/admin_items.py) 做单行试点。** 以 item_id 定位，表单只改 name、txt、ctgry_id、icon_id。优先验证原生表单能否携带打开时的版本和完整业务参数。不能保证时用受限操作表单提交原命令，保持底表只读。使用两个会话交错编辑，确认第二次过期保存被拒、失败无写入、库存数量及使用类型不变、列表和游戏返回新文案。再试类型文案、技能、必杀以及两类玩家分区。类型文案可能尚无物理行，保留按有效类型首次写入的逻辑。
4. **保证单次写入。** [Directus Filter](https://directus.com/docs/guides/extensions/api-extensions/hooks) 可以阻止或校验操作。禁止先调用 Python 写库再让 Directus 重写同一行，也不能在独立连接上先查版本再无条件更新。首选 Python 持有事务并返回新版本，记录操作者和结果。若原生直写，必须先证明同一事务内的条件更新、并发锁和失败回滚等价。涉及内存目录的写入继续走原发布路径。仅当存在独立写入者时再设计事务内变更记录、幂等消费、重试和重启补读。此次不新增事件表。
5. **最后迁移复杂操作。** 保留玩家分栏、标签切换前等待保存、冲突提示和重新读取。卡池增删、整池名单、月历、礼包、加成及编队分别按原事务执行。检查批中一项失败全部回滚、并发冲突、凭据不变、缓存不提前发布。模型、头像、立绘和星级展示含派生数据，不能直接用一张表取代。对通过隔离验收的页面逐项撤掉 Vue 实现，未核实玩法保持关闭。

### 业务代码索引

- 玩家分区与邮件见 [admin_player](../src/database/admin_player.py)、[经验与恢复](../src/game/admin_progress.py)、[库存与编队](../src/database/admin_inventory.py)、[教程](../src/database/admin_tutorial.py)、[好友查询](../src/game/admin/friends.py)。
- 武将、技能、钱包及道具数量见 [admin_definitions](../src/database/admin_definitions.py)。规则解码、星级映射及技能库见 [definitions](../src/database/definitions.py)。公开图鉴和个人发现状态各自遵守原投影规则。
- 运营分别见 [卡池](../src/database/gacha.py)、[加成](../src/database/chara_boost.py)、[登录奖励](../src/database/login_rewards.py)、[礼包](../src/database/gift_store.py)。历史记录的只读建议不新增任何发放或结算能力。
