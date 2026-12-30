# Android 6.3.0 接口返回值参考

[接口清单](V63000_ROUTES.md) · [服务端枚举](../src/game/network_response.py) · [回归](../tests/test_network_response.py)

## 如何读回包

分开记录 HTTP 状态、签名头的 `statusCode`、`id`、`description` 及业务数据。原包 INetBase._callback 保存 ResponseHeader 后检查 isResponseOK。现服业务拒绝由 signed_result.business_error 返回 HTTP 200、签名头 statusCode 200、业务 id 和空对象。HTTP 400、401、409 与同数字的业务 id 无对应关系。客户端本地也能产生错误，例如网络连接失败。不能用格式正确的成功包掩盖未发奖或容量拒绝。

下列名称和值按原包 NETWORK_RESPONSE_ID.cs（Token 0x20005CE）逐项核对，保留原始拼写。含义只解释枚举语义。列出某个码不能证明每个接口都接受它、会显示 description 或有安全重试路径。下表未标注现服使用或实测的条目仅为客户端定义。

| id | NETWORK_RESPONSE_ID 成员 | 含义及适用范围 |
| ---: | --- | --- |
| 0 | `RESPONSE_OK` | 正常响应。按具体业务读取数据，奖励可能已经领取。 |
| 1 | `ERROR_APP_VERSION` | 应用版本不符 |
| 2 | `ERROR_UNKNOWN` | 未知错误 |
| 3 | `ERROR_SIGNATURE` | 签名错误 |
| 4 | `ERROR_SEND_PARAMETER` | 请求参数错误 |
| 5 | `ERROR_SESSION` | 会话错误 |
| 6 | `ERROR_SDK` | SDK 错误 |
| 100 | `ERROR_AUTHORIZE` | 授权失败 |
| 101 | `ERROR_AUTHORIZE_RETRY` | 授权重试 |
| 102 | `ERROR_AUTHORIZE_IMCOMPLETE` | 授权未完成 |
| 200 | `ERROR_TRANSACTION_CREATE` | 创建事务失败 |
| 201 | `ERROR_TRANSACTION_OPEN` | 打开事务失败 |
| 202 | `ERROR_TRANSACTION_CLOSE` | 关闭事务失败 |
| 203 | `ERROR_TRANSACTION_DB` | 数据库事务错误 |
| 300 | `ERROR_CONNECTION_GAMESERVER` | 游戏服务器连接失败。邮件 HTTP 409 实测显示此码，不能表达满仓。 |
| 301 | `ERROR_CONNECTION_DATABASE` | 数据库连接失败 |
| 302 | `ERROR_CONNECTION_PLATFORM` | 平台连接失败 |
| 400 | `DATABASE_NO_RESOURCE` | 缺少资源。现服也用于合成不可用、未开放功能及部分无效战斗状态。 |
| 401 | `DATABASE_NO_RYO` | 両不足 |
| 1000 | `ERROR_MAINTENANCE` | 维护中 |
| 1100 | `ERROR_DEVICE_AUTHORIZE` | 设备授权失败 |
| 1200 | `ERROR_DECOMPRESSION` | 解压失败 |
| 2000 | `RETCODE_EQUIP_REMOVELEADER` | 移除总大将受限 |
| 2001 | `RETCODE_USEITEM_FAILD` | 使用道具失败 |
| 2002 | `RETCODE_USEITEM_DONT_HAVE` | 未持有道具。现服用于 use_item 等缺少材料的分支。 |
| 2003 | `RETCODE_SYNTHESIS_MAT_EQU` | 合成素材已编成 |
| 2004 | `RETCODE_SYNTHESIS_MAT_EMP` | 合成素材为空 |
| 2005 | `RETCODE_DATABASE_ITEM_MAX_OVER` | 数量超限。旧版满仓赠将曾用，邮件页会回标题，已停用。 |
| 2006 | `RETCODE_DELETE_ERROR` | 删除失败 |
| 2007 | `RETCODE_UPDATE_ERROR` | 更新失败 |
| 2008 | `RETCODE_BIGBOSS_DEAD` | 妖魔已被击败。现服也在无匹配战斗等状态使用，不能据此另发击败奖励。 |
| 2009 | `RETCODE_BIGBOSS_ESCAPE` | 妖魔逃走 |
| 2010 | `RETCODE_BIGBOSS_SEASON_END` | 妖魔讨伐赛季结束或不可用 |
| 2011 | `RETCODE_AWAKEEVENT_OUTSIDE_PERIOD` | 觉醒活动期间外。现服也用于没有匹配战斗的扣闘志请求。 |
| 2012 | `RETCODE_SURVIVAL_OUTSIDE_PERIOD` | 生存战期间外或当前请求不可用 |
| 2013 | `RETCODE_EXCHANGE_ANITAMA_INVALID` | 原包提示兑换期外。现服也用于无效商品 |
| 2014 | `RETCODE_EXCHANGE_ANITAMA_NOANITAMA` | 兑换所需あに玉不足 |
| 2015 | `RETCODE_EXCHANGE_ANITAMA_LIMIT` | 商品售罄。现服无限量商品不触发 |
| 2016 | `RETCODE_EXCHANGE_ANITAMA_FAILED` | 兑换失败。现服按用户决定用于目标仓位已满 |
| 2017 | `RETCODE_FAVORITE_ERROR` | 操作中包含已收藏武将，见下表 |
| 2500 | `RETCODE_TOUGH_ENEMY_OUTSIDE_PERIOD` | 强敌期间外或当前请求不可用 |
| 2501 | `RETCODE_SUGOROKU_OUTSIDE_PERIOD` | 双六期间外或当前请求不可用 |
| 2502 | `RETCODE_QUEST_OUTSIDE_PERIOD` | 探索期间外或当前请求不可用，原包提示活动已结束。已上报伤害的守卫正常退出、[续战后同一助战回传 0/0](QUEST_V63000.md#退出战斗与重登续战)均应成功。陌生助战、已换人或未核实的零值仍拒绝。 |

## 好友搜索

| request_check_friend.php 场景 | HTTP / id | 原包行为 |
| --- | --- | --- |
| 可查询的其他玩家 | 200 / 0 | 读取 FriendChkResponse.equip，加载头像 |
| 数字 0、本人或未找到的 ID | 200 / 0 | 保留签名头，数据段为空。显示「ＩＤ入力に失敗しました。」并允许重新输入 |
| 非整数、负数或超过 Int32 | 400 / 无 | 拒绝非法参数。申请等写接口仍拒绝 0 |

6.3.0 MyPageFriendSearchID 在 0x56B670–0x56B690 检查数字并解析整数，0x56B0F8 创建 INetReqFriendChk（回调 48）。0x6A4AA4–0x6A4AF8 没有正文时不创建资料对象。0x56B280–0x56B29C 等待完成，若响应对象为空转步骤 14，0x56AF88 调用 InitSearchIDFailedWin（消息 344）。返回空对象会进入 0x56B118 的 equip 读取。战后 MyPageResultFriendRequest 也先检查响应对象再读 equip。

PazuB 隔离实测。B55zeroResult 输入 0 发出三次请求，旧 HTTP 400 出现再起动和重试。B55retry 的签名 DATABASE_NO_RESOURCE 也会提示回标题，B55click 回标题后重登能进入好友搜索。B55empty、B55absent、B55self 依次输入 0、999999999 和本人 ID，每次 stock_friend 后仅一次 check_friend。空正文触发本页原生提示，OK 后可继续搜索，B55bottom 能进入武将。问卷仅提供 ID 位数回忆，未说明异常响应。

B55valid 搜索另一测试账号，头像和确认窗正常。B55apply 确认后依次请求 stock_friend、request_friend，B55list 的 friend_pending 显示一条记录。B55cancel 撤回时发 friend_pending_delete，重读 friend_pending 后列表为空。

## 好友申请与审批

以下正常业务结果使用 HTTP 200、签名头 id 0。正文 result 属于具体响应，不能用同值的 NETWORK_RESPONSE_ID 代替。双方存档按固定顺序加锁后检查申请和容量。问卷和公开攻略没有给出异常分配表。

| 请求和条件 | 正文 | 6.3.0 原包行为 |
| --- | --- | --- |
| request_friend 首次发出 | result=0，full=false | 消息 368，申请已发送 |
| request_friend 同向重复或对方已申请 | result=3，full=false | 消息 913，申请中。原申请方向不变，保留原有 status 和 rem_friend 语义 |
| request_friend 本人满员 | result=1，full=false | 消息 352。一般在 stock_friend 后由原包先拦截 |
| request_friend 对方满员 | full=true | 消息 354，对方已满。不会写入申请 |
| approval_friend 已撤回，或申请人存档已删除 | result=1，full=false，status=false | 消息 356，申请已撤回。确认后刷新 stock_friend，不建立关系 |

MyPageFriendRequestTask.Update 0x679740–0x6797DC 先检查 full，再判断 result 3、1。步骤 8、6、5 在 0x679830–0x6798C0 分别选择消息 913、354、352。MyPageFriendApproval.Update 0x56761C–0x567640 先比较本人好友数和上限，再读 full。0x5678C8–0x5678D8 检查 result 1，步骤 26 在 0x568180–0x5681A0 取消息 356。消息编号为 mypage_msg.txt 零基索引。

PazuB 桥接包、独立 MySQL、账号 100000000 与 100000001。B57old 同向重复仍显示已发送。B57fixed 和 B57cross 分别验证同向和反向申请中，B57outgoing 仅一条，B57clear 撤回后可进入武将。B57theirFull 在确认前使对方达到 50 人，发出 request_friend。B57mine 本人满员只发送 stock_friend，刷新后才满员的服务端分支由签名回归覆盖。B57withdraw 普通撤回和 B57removed 删除申请人存档均显示「フレンド申請を取り消されました。」。B57recovered 重新读取列表后能进入武将页。删除场景旧签名头 400 由接口测试复现，未在旧版实测其重登状态。

## 创档前的续战查询

6.3.0 TitleDirector 读取设备 BattleSaveData。若有本地返回键，update_mobaname 后、user_account_delete_check 和 title_param 前就会发 INetReqBattleReturnCheck（0x6BEA44）。只读本人场次，不能要求已有武将存档。两个标志都为假时进入后续标题判断，不能据此创建玩家或发放物品。

| request_battle_return_check 条件 | 返回 | 处理 |
| --- | --- | --- |
| 有效会话、非空字符串返回键，账号还没创档或找不到本人可恢复的对应场次 | HTTP 200，业务 0 | battle=false，bigboss=false |
| 匹配本人有效普通战或教学场次 | HTTP 200，业务 0 | battle=true |
| 匹配本人仍可恢复的妖魔战 | HTTP 200，业务 0 | bigboss=true |

保留原返回键类型和非空校验、会话校验与其他玩法入口的存档要求。实测旧版收到 409 后自动重试并停在通信错误，见[新档验收](FIRST_PLAY.md#新账号连续实测)。

## 好友撤回与删除

6.3.0 的 MyPageFriendPendingList.exitDelete（0x56aaa8）用 `friend_id` 撤回申请。MyPageFriendApproval.Update（0x567578）拒绝申请、MyPageFriendList.Update（0x56873c）删除好友都用 `tgt_id`。成功回调 0x6a4598、0x6c18b8 不读业务字段，随后重新获取列表。

| 场景 | HTTP | 业务 id | 客户端行为或服务端约束 |
| --- | --- | --- | --- |
| 正常移除、重复移除或展示列表后对方删档 | 200 | 0 | 空对象。撤回刷新 `friend_pending`，拒绝和删除刷新 `stock_friend`。仅清理指定双方对应关系 |
| 目标是自己 | 200 | 400 DATABASE_NO_RESOURCE | 拒绝，不走列表刷新 |
| 目标编号非正整数或布尔值 | 400 | — | 拒绝无效输入 |
| 操作者已删档 | 409 | — | 不修改关系 |

隔离服模拟器复现过对方删档后撤回收到 HTTP 200、业务 400 并回标题。修复后撤回、拒绝、删除均在原列表刷新，其他好友保留，底部武将入口可用。此次回标题后重新登录也能操作，未复现持续失灵。玩家问卷 02:59:20 仅提到刷新，未提供删档时的返回码。上述行为依据客户端回调和实测。

## 觉醒与邮件场景

表中省略 request_ 和 .php。状态变化以服务端事务提交后的库存、活动记录与钱包为准。证据来自 PazuB 6.3.0 隔离桥接包、原包方法及签名接口测试。

| 接口与条件 | HTTP / id | 读取结果和状态变化 | 验证 |
| --- | --- | --- | --- |
| awake_event_start、awake_event_special_start，选定助战后 | 200 / 0 | 读取 battleSeq 和 areaParam。未确认前不扣闘志 | 模拟器 |
| use_bp_awake_event，有匹配战斗 | 200 / 0 | 读取 m_bp_rec_all。单场只扣一次 | 模拟器及重复请求测试 |
| use_bp_awake_event，未开战 | 200 / 2011 | 拒绝，闘志不变 | 签名测试 |
| battle_clr，武将掉落 | 200 / 0 | chara_array 中的 char_id 和 serial_no 确定合成材料。同场重试不重复发卡 | 模拟器及签名测试 |
| grace_synth，同名素材开槽 | 200 / 0 | 客户端继续请求活动奖励检查。动画中余额可能尚未刷新 | 模拟器 |
| grace_synth，素材无效或合成条件不满足 | 200 / 400 | 现服合成业务拒绝。不能只凭枚举猜测应返回 2003 或 2004 | signed_character_routes |
| awake_event_reward，普通觉醒达到新值 | 200 / 0 | 空对象。增加差额对应的両，重读 mypage 刷新 | 模拟器 |
| awake_event_special_reward，第一次切换 | 200 / 0 | next 为 true，读取 awakeLv、nowChara、nextChara。直接赠将或满仓转邮件，与进度同一事务 | 模拟器 |
| 同接口，未提升、重复检查或已到最后一名 | 200 / 0 | next 为 false。仅新的觉醒增量有両，不再赠送下一名 | 模拟器及签名测试 |
| adv_part_chara_get，确认赠将弹窗 | 200 / 0 | chara_id_list 为 JSON 字符串，仅检查剧情解锁，不再发将 | 模拟器 |
| exchange_anitama_execute，可兑换 | 200 / 0 | 扣价一次并发货，重读原标签页 | 模拟器与签名测试 |
| exchange_anitama_execute，无效商品 | 200 / 2013 | 客户端提示兑换期外，不发货 | 原包分支与签名测试 |
| exchange_anitama_execute，余额不足 | 200 / 2014 | 必要なあに玉が足りません。确认后重读列表 | 模拟器与签名测试 |
| exchange_anitama_execute，商品售罄 | 200 / 2015 | 売り切れです。只核对客户端，现服没有限量配置 | 原包分支 |
| exchange_anitama_execute，目标仓位满 | 200 / 2016 | 提示兑换失败、可能已售罄，余额、持有数和兑换次数不变 | 用户指定、模拟器与签名测试 |
| mail_open，赠将附件可领取 | 200 / 0 | updateChara 为 true，updateItem 为 false，领取一次。再次打开不重复入库 | 模拟器及签名测试 |
| mail_open，赠将仍满仓 | 200 / 0 | 只查看正文，附「未受領」及腾出空位提示。money、anitama 均为 0，updateChara、updateItem 均为 false。服务端保留未读与附件 | 用户指定、模拟器与签名测试 |
| mail_all_open，含满仓赠将 | 200 / 0 | 按接收时间、UID 升序处理，放不下的赠将整封保留。只汇总可领取的奖励。原包批量响应无 updateChara 字段 | 用户指定、模拟器与签名测试 |
| send_chara_storage_room、return_chara_wating_room，已收藏副本正常转移 | 200 / 0 | 保留星标。页面能识别 2017，但收藏本身不阻止存取 | [模拟器与签名测试](STOCK_LIVE.md) |
| use_item，召唤或存活期间原样重试 | 200 / 0 | 空对象。原包重读 bigboss_list，已存活时不重复扣符 | B52summon 与签名回归 |
| use_item，妖魔符不足 | 200 / 2002 | 显示妖魔符不足，返回列表后底栏可用 | 6.3.0 模拟器，B52refused 由耗尽后仍打开的旧确认窗触发 |
| use_item，妖魔符不在活动期 | 200 / 2010 | 排名期间外提示，不能把所有道具错误都归入此码 | MyPageRaidList 0x62B254–0x62B260、mypage_msg.txt 第 602 行、B51outside 隔离夹具 |
| bigboss_ready、bigboss_help，目标逃走 | 200 / 2009 | 刷新妖魔列表，底栏仍可进入武将。求援按照本人 uid 对应的目标判断，不能分享新目标 | [模拟器与签名测试](RAID_COOP.md) |
| bigboss_help，上一只已击败 | 200 / 2008 | 保持击败状态，即使时间已过逃走期限 | 签名测试 |
| stock_sell，列表含已收藏武将 | 200 / 2017 | 返回收藏保护提示，整批回滚。编队、初始武将、已装备宝珠等其他保护不套用此码 | 原包与签名测试 |
| synth、awake_synth、grace_synth，消耗素材已收藏 | 200 / 2017 | 不消耗素材或両，目标武将本身的收藏标记不触发此错误 | 原包与签名测试 |
| grace_hoju_synthesis，素材狐已收藏 | 200 / 2017 | 不消耗狐狸，不替换宝珠。通用通信错误，点 OK 重发。重启重读库存 | 原包实测与签名测试 |
| mail_open，本人邮箱找不到合法 UID | 200 / 0 | 统一显示失效通知并提示重开列表，无奖励、无库存变更。不能区分他人的信与已淘汰的信。空值或非字符串仍拒绝 | 用户指定、模拟器与签名测试 |
| mail_open，両、あに玉或道具放不下 | 200 / 0 | 显示未受领原因和正文，整封未读，全部增量为零 | 用户指定、模拟器与签名测试 |
| mail_all_open，部分附件超限 | 200 / 0 | 按接收时间、UID 升序跳过整封，返回实际领取量，不拆分 | 用户指定、模拟器与签名测试 |
| mail_open / mail_all_open，附件定义缺失、道具用途冲突或赠将不可用 | 200 / 0 | 单封显示未受领原因，批量跳过该信。不发其中任何一项，保留未读与领取资格 | [模拟器对照与签名测试](MAIL_LIVE.md) |
| mail_open / mail_all_open，缺少存档 | 409 / 无 | 仍拒绝 | 实现与存档回归 |
| savedata_check，存档存在或不存在 | 200 / 0 | 读取 result 1 或 0。INetCheckSaveData.callback 另检查 isResponseNoResource（400），不能从此推导其他接口也会自行恢复 | service、6.3.0 原包 |
| sell_evo_item，材料不足或余额溢出 | 409 / 无 | 拒绝扣除和发放。MyPageCharaEvoItem.Update 0x5510CC–0x551190 请求更新余额，错误进入通用窗口，关闭后可重发原参数。未找到专用容量错误码 | 原包分支与签名测试 |
| mail_list，已满 300 封又有新信 | 200 / 0 | 按接收时间及 UID 降序保留新信，淘汰最旧信件及未领附件。每页 20 封 | 模拟器与数据库测试 |

## 定位依据

- 6.3.0 ARM64 的 ResponseHeader.isResponseOK (0x6D52AC)、INetBase._callback (0x6A0C24)、isError (0x6958B4) 区分成功数据与错误。MyPageMail.Update (0x5D1640–0x5D1654) 对非零 id 走 CreateNetworkErrorWindow。旧方案 2005 回标题可能跳过全局点击标志清理，详见下文。新方案在当前页展示实际正文，原包本页临时显示已读，重新请求 mail_list 才恢复未读。
- 出售 0x562E9C、强化 0x561A38、觉醒 0x54A574、加护 0x555FFC 比较 0x7E1。system_msg.txt 第 60 行为「お気に入り武将が#n含まれています。」。客户端可能在选择后才遇到库存变更，服务端在写事务内以当前素材状态判断。

- INetReqMailOpen.req 的 107 是 RESPONSE_CALLBACK_ID，不能当作业务返回码。MyPageMail 读取 m_ret_header 并创建通用错误窗口，成功时读取 updateChara 和 updateItem。批量打开需单独核对。
- MyPageArmyStart 第 94–108 行区分普通和特殊入口。MyPageCharaAwake 第 843–864、979–1044 行和 MyPageArmyGiftTask 第 82–172 行明确后续检查、赠将弹窗与剧情请求。mypage_msg.txt 第 750 行显示剩余数量，第 754 行说明赠将，第 687 行说明邮箱上限。
- [觉醒回归](../tests/test_awakening_route.py)、[邮件回归](../tests/test_mail.py)、[活动实测](BOARD_EVENTS.md)区分原包行为和现服指定规则。

## 收藏冲突实测

在隔离 MySQL 上选好素材后将测试副本标为收藏，再从 6.3.0 原包确认。没有修改客户端请求。两次均显示「通信エラー」标题及「お気に入り武将が含まれています。」正文，7 张武将和 10900 両不变。

- 觉醒合成页实际发送 grace_synth，返回 2017。确认后回到觉醒主将选择页，未自动重新请求库存。
- 卖却页发送 stock_sell，返回 2017。确认后依次请求 mypage_chara_stockchara、num_stock_chara，回武将菜单。
- 证据为 artifacts/duo19/server41.log 与 B40favorite、B40ack、B40blocked、B40return。后续实测见下。

### 6.3.0 收藏素材与重发

- 隔离服 server42.log，B42power5/6、grace5/6、tanuki、tan6。强化页 synth 以 5 为目标、21 为素材。觉醒页用同名 21 开槽走 grace_synth，单独使用 788 走 awake_synth。三者均返回 2017，提示包含收藏武将，点 OK 回各自主将选择页。库存 9 张，10900 両不变。MyPageChara 的 AddChild 注册 Awake 与 KagoHouju，未见独立 Grace 按钮。
- 更正原分析。MyPageCharaKagoHouju.Update 的 0x55ACF0 比较属于通信临时对象。实际提交 m_iNetReqGraceHojuSynthesis 后，方法记录第 278–293 行走通用错误窗。25 的一个空槽选狐狸 4039 的 4101，未选的第二组为 (-1,-1)。选后收藏，收到 2017，OK 重发相同请求仍被拒绝。B42orb5/6、refresh 显示库存未损失，冷启动后重新进入显示「加護宝珠合成不可」。按用户决定保留 2017 与收藏保护，重启刷新，不能假报成功。

### 从邮件错误回标题后公共菜单失效

- 只在隔离环境复现。server42.log 的旧邮件逻辑配当前路由得到 HTTP 409，点再起動。server44.log 加载 4645647 的旧邮件逻辑和相应路由得到签名 2005，确认后回标题。两者重新登录、关闭公告后，底栏武将点击均未发出请求。409 组还观察到邮箱不可点、切后台回来未恢复，Android 窗口焦点在游戏，输入分发未冻结。
- 2005 组 B44home、mail、rehome、touch、event、event3。冷启动同一满仓档可打开邮箱。回标题重登后中央活动按钮仍触发 mypage 和 mypage_stage，进入活动列表后底栏武将仍无响应。故障范围指向公共菜单。MyPageMail.Update 在邮件交互期间调用 MyPageCockpit.SetModeSeletBoxCollider(false)，正常正文结束时传 true，网络错误进入另一分支。未读取运行时碰撞器状态，不能断言该开关是唯一原因。当前满仓预览已消除这个错误入口。未发现可从响应头恢复公共菜单的字段。

### 公共菜单点击检查与恢复

- 6.3.0 ARM64 的 MyPageCockpit.Init 在 0x5C0624 关闭按钮 BoxCollider，Update 在 0x5C1E2C–0x5C1E5C 检查入场动画和 m_frameInBoxCollderOnDisable，符合条件才重新打开。MyPageHomeMenuTop.Start 也有启用调用。
- 还存在独立的全局标志 Common.GlobalWork.m_isMyPageButtonPushCheckInvalid。MyPageButtonCallback.Chara 和 Mail 写入 m_retVal 3 和 9。MyPageDirector.MyPageButtonPushCheck 在 0x5CA134–0x5CA150 先检查全局标志，置位就直接返回，根本不会读取 m_retVal。
- MyPageMail.Update 选中单封后在 0x5D1E1C–0x5D1E5C 取邮件、发请求、禁用碰撞器并置位该标志。正常结束分支 0x5D16C8 / 0x5D175C 恢复点击区域，0x5D1704 / 0x5D17A0 清标志。通信错误进入通用窗口后可能绕过这两个分支。未发现重登响应可直接清标志的字段。以上基于原包控制流和操作对照，没有读取运行中内存。
- B46normalTap 为正常从「タイトルへ戻る」重登成功。部分旧 2005 实验停在确认框，未成功回标题。B48overflow 使用 c82a2da 的邮件逻辑触发 HTTP 409，回标题后已加载修复版，B48tap 仍无法进入武将。左侧「メニュー」可打开，重新进入和再回标题均没有恢复底栏。彻底关闭游戏后用同一隔离存档、同一封信重试，B48latest 显示未受领，B48ok 能正常发起 mypage_chara。见 [邮件实测](MAIL_LIVE.md)。服务端预防已知业务错误，真实断网仍可能需要冷启动。

#### 空邮箱切到武将页的中断对照

PazuB 6.3.0 桥接测试包，服务端 5fcc701，独立 MySQL。资料快照 7547 行，回读差异 0。证据在 artifacts/duo19/server67.log 及 B67 开头的截图。以下各次均从空邮箱点击底栏「武将」，没有选中单封信。

| 中断方式 | 客户端和请求 | 恢复结果 |
| --- | --- | --- |
| 暂停 ADB 反向转发两秒 | short 显示 ERROR_CONNECTION_GAMESERVER | 恢复转发后选「リトライ」，retry 进入武将页 |
| 同样暂停两秒 | restartErr、timeout2 停在通信中 0/2 超过 90 秒，游戏服没有收到 mypage_chara | 强停后冷启动，back 回到邮箱，finalStock 能从底栏进入强化页 |
| 临时隔离 HTTP 服务对 mypage_chara 连续返回四次 503 | unavailable 显示 ERROR_CONNECTION_GAMESERVER，恢复游戏服后选「再起動」 | return 回标题，重登后 relogin 成功进入武将页，日志可见 mypage_chara、mypage、equip_data、evo_item_stock |

转发中断只模拟测试链路故障，无法据此确定公网超时或自动恢复时间。0/2 等待发生在进入武将页时，和回标题后点击底栏没有发起请求分开排查。503 是隔离测试注入的 HTTP 状态，不作为游戏业务码。

同一档预置五张冷血足軽。第一次 synth 消耗序号 0，弁丸 Lv1 → Lv2，1000 → 900 両。第二次消耗序号 1、2，在服务端记录 HTTP 200 后、确认结果前强停。restart、stock 和再次冷启动的 finalStock 均与账本相符，弁丸 Lv4、剩余序号 3、4、余额 500 両。全程仅两次 synth。此处验证已入账后重登，未覆盖提交前断线或重复提交同一报文。

### あに玉兑换

MyPageAnitamaExchange 0x71B184–0x71B1AC 对 id 减 2013，按 0xDED1CA 跳表分到 0x71B1B0、0x71B590、0x71B530、0x71B560，分别显示 mypage_msg.txt 第 814–817 行。不能把余额不足、库存容量和商品限量合并。

server45.log、B45no、ok、full、fresh、next、wallet。素材标签 exchange_type=1，炎丸薬的 em_id=1001001，价格 50。余额 0 触发 2014，库存 99 且余额 10000 触发 2016。两个弹窗 OK 都重读原标签。随后兑换 1001002 成功，回本阵余额 9950。测试中从外部改变余额，列表刷新不保证同步顶栏，确认扣费要同时核对账本和 mypage。

## 饭屋错误窗口

MyPageRestaurantMenuBase 0x6397A8 检查 INetBase.isError，错误路径 0x6397CC 进入 CreateNetworkErrorWindow。ResponseHeader.isNoRyo（0x6D693C）比较 401，未找到此页面调用它的证据。现有 [饭屋规则](RESTAURANT_HOME.md) 保持不变，未确认 401 能避免返回标题。

## 战后确认页的底栏

6.3.0 MyPageResultFriendRequest.Start 在 0x5F7208 关闭底栏碰撞器，0x5F7224 调用 SetFrameInBoxColliderOnDisable。MyPageCockpit 在入场时检查自身的 m_frameInBoxCollderOnDisable（+0xA4）。该标志属于页面实例，与邮件路径写入的全局点击标志分开。Update 在 0x5F7624–0x5F7664 等待 066 完成，随后读取 SupportBonusResponse.friend_p_add，不能用空对象代替响应。未证实这里会导致跨标题重登失效。现有 066 重发规则见[助战记录](SUPPORT_NOTICE.md)。

## 战后零点助战确认

6.3.0 MyPageResultFriendRequest.Update 在 0x5F7470–0x5F74EC 使用出战所选行发送 066。0x5F7804 判断是否为负编号，正编号在 0x5F7884 才发起好友查询。确认时可能已经无法查询借出的好友。

| request_support_bonus 场景 | HTTP / 业务 id | 结果 |
| --- | --- | --- |
| 本人存在，已结算且尚未确认，目标、身份和 0 点与出战记录一致 | 200 / 0 | 消耗一次确认记录，friend_p_add 为 0，返回本人真实余额及上限。解除好友或对方删档不阻塞 |
| 点数、身份或编号被替换，或缺少记录、已确认 | 200 / 400 DATABASE_NO_RESOURCE | 不发点，不消费其他有效记录 |
| 待发点数为正，助战关系已失效 | 200 / 400 DATABASE_NO_RESOURCE | 保留双方资格检查，拒绝入账 |

见[助战实测](SUPPORT_NOTICE.md#战后零点确认)。

## 协战者删档

仅限其他协战者的存档已删除。6.3.0 的 INetReqBigBossResult 上报个人伤害和倍率，INetReqUseItem 发送道具号及数量，客户端均不提交参战名单。

| 接口与前提 | HTTP / 业务 id | 处理 |
| --- | --- | --- |
| bigboss_result，当前参战者有效，目标存活，本次伤害致命 | 200 / 0 | 返回 BigBossResultResponse。保留已造成的伤害，按剩余 HP 计算有效伤害。只给仍存在的贡献者一次结算 |
| use_item，发现者用符，之前逃走的妖魔仍记录已删档的参战者 | 200 / 0 | 正常结束旧场并召唤，重读 bigboss_list。重发不多扣符 |
| bigboss_result 无匹配场次和收据，或进行中的战斗失去发现者存档 | 200 / 2008 RETCODE_BIGBOSS_DEAD | 保留拒绝，不发奖励 |

前两行旧实现都误报 2008。见[协战记录](RAID_COOP.md)。

## 妖魔符余额的两处读取

MyPageRaidList 0x62A364–0x62A36C 读 bigboss_list.itemNum 更新右上角，0x62ACF0、0x62AD5C 则用 GlobalWork.GetUserItemData(10).num 判断能否打开确认窗并填入数量。INetReqUseItem.CReqUseItemResponse 只有 m_bp_rec_all，未发现可修改全局道具数量的返回字段。

B52expired 在召唤后保持同一页面，推进测试服时间，选择旧目标得到 2009，刷新后首格未发现、右上角 0。B52none 确认窗仍显示旧值 1。确认后 B52refused 返回 2002，未扣符未生成，B52menu 可进入武将。重新进入讨伐会请求 user_item，B52reopen 点击未发现格直接提示缺符，不再请求 use_item。

### 两张符的对照

6.3.0 的 updateNumItem（0x62A60C–0x62A71C）只写标签、调整宽度。INetReqUseItem.callback（0x6A2424–0x6A24D0）在 m_recoverFlag 为 1 时解析恢复数据，没有向 UserItem.num 赋值。MyPageRaidConfirmation.getConnectParam 在 0x620FD4–0x6210A0 仅对 UPDATE_ITEM（步骤 7）创建 INetReqUserItems。普通确认请求是 bigboss_ready。

隔离服 B54first 有 2 张。召唤后 B54after 右上角和库存均为 1。B54ready 进入出击确认，推进隔离时钟后返回，B54stale 仍显示 2。退到讨伐主页再入只请求 bigboss_top、bigboss_list，B54again 仍为 2。经本阵重新进入后先请求 user_item，再读主页和列表，B54fresh 确认窗显示 1。没有改动实际余额、延迟召唤或强制跳转。

## 083 战败窗口的成功回包

`request_shop_item.php` 返回 HTTP 200、签名头 id 0 时仍须区分调用场景。6.3.0 GameGameOver.initWindow 直接读取 `shop_items[0].price`。空数组会令战败画面停在暗幕，不能选择放弃。[商店与战败窗口](SHOP_LIVE.md#战败时的复活药询价)共用目录，首项是单个复活药。实际消耗需要本人的已开战场次和库存。

有药使用时，request_use_item 成功扣除 1 个。无药时可先走商品 5 的本服免费订单。放弃后确认「はい」回本阵，不发通关奖励。见 [银钥匙战](../tests/test_silver_battle.py) 和 [订单回归](../tests/test_shop_live.py)。

## 089–098 本服免费订单与总大将

| 场景 | 实际响应和状态 |
| --- | --- |
| 商品、换装、阶梯或抽取建单合法 | RESPONSE_OK，返回本人订单 id，不提前交付 |
| apply 通过校验或同一笔交易重试 | RESPONSE_OK，首次交付，重试返回原结果。换装重试不得抵消之后的解除操作 |
| 订单异主、取消、跨品类或伪造，重复领本周福袋 | DATABASE_NO_RESOURCE（400），不改变库存。格式错误与正常的业务拒绝分开测试 |
| 总大将未命中，随即又查本次捕获资格 | RESPONSE_OK，保留目标，首次免费资格已消耗。原先 400 会使 MyPageBossGet 提示返回标题 |
| 关卡、目标、等级错误或已经命中后再索取资格 | DATABASE_NO_RESOURCE（400），不新增武将，不复用已结算资格 |

B94 实测 142 未命中后第二次询价曾返回 400。B95 在隔离库仅给抽取随机源设种子 71。相同关卡先抽 149，再通过两份独立的本服免费订单抽 156、142，各入库一人，最后一人等级 27。未助战积分为 0。普通抽卡结果和订单确认详见[本服规则](SHOP_LIVE.md)。

## 武将说明、外观券、阶梯选择与补充箱子

下表的 0、400 为 HTTP 200 中的签名响应头 `id`。HTTP 404、409、400 在对应行单独标明。[实机触发记录](CLIENT_TRIGGERS.md)区分正常请求和仅能通过协议测试构造的异常输入。

| 场景 | 响应及后续状态 |
| --- | --- |
| 已知武将且已配置说明 | 0 `RESPONSE_OK`，按 `em_id` 返回 `name` 和 `description`。正文缺失或未标记时不显示按钮，直接查询为 HTTP 404。 |
| 有券，目标为可选的新外观 | 0 `RESPONSE_OK`，扣一张。相同目标已生效时重发仍为 0，不再扣券。解除为 0，不改变券数。 |
| 无券仍直发变更、非本人实例、默认或未关联的外观 | 400 `DATABASE_NO_RESOURCE`，不扣券、不改实例。正常无券时客户端走免费订单。 |
| 阶梯选择页关闭 | 0 `RESPONSE_OK`。有可用组时返回 `select_step_up_gacha_id`，无可用组时字段为 0，原包可关闭页面。缺任一步赠品时旧面板建单或抽取为 400 `DATABASE_NO_RESOURCE`，不耗券。 |
| 箱子补充 | 0 `RESPONSE_OK`，返回 `numRemain_`，库存不变。处于幻玉期、未开箱或名单不可用时为 400 `DATABASE_NO_RESOURCE`。活动抽取错传友情编号 1 同样拒绝。 |
| 教程旧检查点 | `progress=1` 可重复确认，0 `RESPONSE_OK`。直接提交 8、9 等或类型不符为 HTTP 400，缺档为 HTTP 409。 |
| 剧情赠礼 | 有效赠礼返回 0 `RESPONSE_OK`，重发只读原领取状态。未授权脚本或礼物为 HTTP 404，容量不足为 HTTP 409，领取标记保持未领。这些是隔离配置测试，未在随包脚本触发。 |
