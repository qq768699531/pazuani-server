# 005 礼包列表与发放

## 6.3.0 依据

原版资料根目录为 Pazuani-6.3.0/evidence/unity-recovery。cpp2il-recovery/types/Assembly-CSharp/method_dumps 下的 MyPageDirector_methods.txt 第 206 行、MyPageNews_methods.txt 第 193–210、260–278 行确认主页调用、等待窗口及刷新状态、道具和武将库存。INetReqGiftParamList_methods.txt 的 req 通过 NetworkManager_methods.txt 第 1765–1806 行写 session_id、user_id、device_id，回调解析 GiftParamListResponse。没有指定礼包编号或单独确认领取的请求。

il2cpp-input/libil2cpp.so 中 MyPageBonusConfirmTask.Update 0x65C74C–0x65C978 复制全员、邀请、Mobage 好友、回归列表，依次显示并检查 preEntry，跳过 startPlayGiftList。0x65C97C–0x65D018 每行只显示首个正数奖励，按两、友情点、武将、进化素材、使用道具、魂玉排序。两和魂玉为增量，友情点及物品读取更新后数量。0x65CD7C 的 em_icon 经 MyPageBonusConfirmWinTask 传给 UseItemConfirm_SetCharaImage 的 modelId。0x65DB04–0x65DCD0 回归只显示使用道具。MyPageCharaEvoItem 和 MyPageArmyTop 读取存档 evo_item_max 和 storage。

unity-export/ExportedProject/Assets/Resources/message/japanese/mypage/mypage_msg.txt 第 515–526、542–543 行包含四天新手活动、邀请码双方、好友邀请、事前登记召集令状、回归及全员默认文案。邀请 id 大于零显示人数，其他情况显示被邀请。事前登记图标 48 不能确定道具编号。这些未启用的资格和奖励均不生成。

[全员登录特典报道](https://app.famitsu.com/20130313_139048/) 和 [官方邀请码说明](https://www.racjin.co.jp/pazani/help/c.html) 只证明历史活动和功能。未找到原服 500 两、回归门槛、邮件溢出或重试规则的依据。

## 用户确认的项目规则

- 后台管理全员、回归礼包和进化素材定义，初始为空。使用道具取 item_master，库存按 item_id，响应按 use_item_id。用户指定两者的现有映射固定，后台只能查看使用类型，未持有或数量为零也不能修改。武将用公开定义和实际等级，复用入库与历史发现记录。保存时按整组版本检查，新活动由服务端分配编号。有效期内延期保留编号与进度。用户指定已到结束时间的回归活动重新排期到当前或未来时分配新编号，事务内清除旧资格和旧领取计数。全员活动改期沿用编号及领取记录。删除后重建视为新活动。
- 完成教程后生效。活动为 Unix 秒左闭右开，新存档也可领。全员每活动一次。004 登录请求 rmode=0 在读取签到表之前独立记录 UTC 日期，无签到表也记，预览不记。首次不算回归。登录日期差达到活动配置天数时增加一次资格，可反复满足，资格保留至领取或活动结束。005 只消费有效期内的资格。
- 005 在玩家写事务中按活动顺序检查存档容量。武将总数和每种进化素材使用主页当前扩容值，使用道具只校验协议整数范围。放不下则暂缓整包，其他活动继续。友情点截到上限，两和魂玉溢出时整项入邮件，不回显未直发的增量。邮件领取见[069 和 070](MAIL_LIVE.md)。
- 每个活动独立计算已获资格和已领次数。库存、余额、邮件和领取计数同事务提交，异常回滚。每项直发奖励单独一行，重复查询不重放，断线可能错过弹窗。没有可领奖励时返回空列表及 preEntry=false。

## 两名玩家同时进入主页

原包 005 直接查询并发放，无需玩家逐个确认。上文的全员活动报道和问卷 C01、C05、C12、C13 没有说明原服如何处理并发。以下只描述本项目接入方式。

两名玩家首次领取同一种使用道具时，各自的存档锁不能隔开空的库存索引范围。临时 MySQL 中将两条签名请求的容量检查对齐后，InnoDB 记录了两个不同账号首次写入 player_items 时的死锁，导致一方收不到回包。当前单进程服务在获取数据库连接前按序处理 005 请求，领取事务结束即释放。配置仍共享读锁，库存和领取凭据仍在原事务更新。其他调用共用的 grant 不获取该锁，避免在已有战斗或邮件事务中再次排队。

[双账号签名测试](../tests/test_gifts.py)检查两名玩家各得一份、物品类型与持有量正确、再次查询不重发。

## 使用道具资料

网络检索未发现原服 item_master 记录或详情 txt 原文。[FC2 登录奖励记录](https://puzani.wiki.fc2.com/wiki/ログインボーナス)可核对士気回復薬及两种令状。[法米通 2.10 更新报道](https://app.famitsu.com/20130219_131331/)展示两种令状用于稀有抽卡。[玩家强敌战笔记](https://note.com/4ramak1/n/n3738307aaa79)说明戦国絵巻用于戦国ガチャ。[运营公告存档](https://applion.jp/戦国パズル!!あにまる大合戦/iphone-549075245/news/?start=100)列出普通和大戦国絵巻。

6.3.0 的 dump/dump.cs 第 83318 行起列出 GlobalWork.ItemIconType，第 83482 行起列出 UserItemType。GetUserItemData 在 0x730D78–0x730D98 将枚举与库存 item_id 比较。INetReqUserItems 读取 user_items，INetReqItem 传 itm_id，详情来自 item_param。下表行号对应前述 mypage_msg.txt。

| 名称 | 库存 ID | 图标 ID | 说明依据 |
|---|---:|---:|---|
| 士気回復薬 | 0 | 45 | 第 27–28 行，采用客户端恢复士气原句 |
| 召集令状 | 3 | 48 | 第 262–266、514 行，按单次免费稀有抽卡用途还原 |
| 大召集令状 | 4 | 49 | 第 271–278 行，按免费十连用途还原，省略活动保底与赠送宣传 |
| 黒の巻物 | 22 | 65 | 第 540–541 行，实调与推断见[教程](FIRST_PLAY.md) |
| 戦国絵巻 | 24 | 147 | 第 305–312 行，按三连战国抽卡券用途还原 |
| 大戦国絵巻 | 29 | 189 | 第 313–319 行，按十连战国抽卡券用途还原 |

按用户确认的暂定规则，六条定义的 use_item_id 和 ctgry_id 分别填本条库存 ID。两列均未找到完整的原服字段映射。日文说明仅复原用途，尚未证实与原服详情逐字相同。启动只插入缺失定义，保留后台编辑，不创建玩家库存、礼包或抽卡权限。
