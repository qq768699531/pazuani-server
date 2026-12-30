# Android 6.3.0 新档与教程

## 服务端验收

[登录到重登](../tests/test_game_http_journey.py) 在临时 MySQL 上启动回环 HTTP 服务，经过与正式服相同的 ServerHandler 和代理头校验。用项目的 Mobage 桥接接口取得账号，按 6.3.0 的 NetworkManager 第 697–711、1000–1002 行、_FetchToken_d__250 第 74、111–123 行及 _SendVerifier_d__253 第 41–72、98–103 行提交令牌。SDK 和 Unity 使用不同设备标识。按 SystemTask 第 335–385 行、TitleDirector 第 86–93、703–708 行检查启动参数、教程进度和账号状态，再从标题分流。行号对应原包恢复目录的各类方法转储。

同一账号完成创档、首战、领取黑卷和普通合战 2001，退出 SDK 后验证旧会话不能再授权，重新进入首页核对库存和黑卷。测试使用空资源清单，按首次启动规则初始化卡池，不覆盖资源下载、第三方 Mobage 服务和真机显示。

[三条初选续战](../tests/test_tutorial_live.py) 的 StarterResumeTests 以三个新账号分别选择 0、1、2。按 FirstPlayDirector 第 516–533、659–678 行和 INetReqMyPage 第 51–89 行核对首战恢复时的初选下标、出战武将和首页状态。新会话重取首战沿用原返回键，结算后再换会话读取进度 8，重复领奖只得一张黑卷。完成后标题返回首页，首页主将分别为 1、5、9。测试按 AccountServer 启动顺序初始化道具定义，仅更换签名请求中的会话标识，不验证外部 SDK 登录或客户端画面。

从创档进入首战，在重建服务后领取教程黑卷，使用该卷抽取已配置武将并进入物语 101。对应 [启动到抽取](../tests/test_update_mobaname.py)、[首战和重播](../tests/test_tutorial_live.py)、[黑卷并发](../tests/test_black_scroll.py)。三者都使用正式签名分派和临时 MySQL，测试名单只在隔离库启用。

| 阶段 | 客户端证据与服务端行为 |
| --- | --- |
| 初选 | [创档事务](ARCHITECTURE.md)按选择保存 1、5、9 中的一人。重试初始化不重新授予。 |
| 重播 | FirstPlayDirector 0x789C58 新建空队伍，0x789D08、0x789D30 依次按相同下标读取 firstTeamList 和 stockCharaList，0x789D48 调用 List.Insert。首人位置只能是 0。重播另选武将只用于本次演示，0x78A208–0x78A244 区分重播和首次初选。两者都取新教程序列，助战沿用存档初选。 |
| 进度 | INetReqTutorialProgress.callback 写入 progress、new_tutorial。GlobalWork.isNewTutorial 0x730B3C–0x730B84 检查重播、教程标志和完成值 9。首页和进度口都按待教程状态返回标志。MyPageBattle 0x5B75C8–0x5B75D4 仅提交 FORMATION_1。其他枚举存在于 dump.cs 第 83526–83540 行，没有找到逐级写入请求。011 只接受整数 1，拒绝直接写入 8、9。 |
| 重进 | TitleDirector 第 836–850 行可调用 FirstPlayDirector.SetInitStepTutorial。后者第 17–21 行设置步骤 23，对应 dump.cs 第 27976 行 INIT_SAVEDATA。第 516–533 行从初始化进入 INetNewTutorial。若首战已结算但未领奖，允许重复确认该场免费士气和上报结果，不恢复已失效的战斗返回键。 |
| 出战 | request_new_tutorial 返回四波敌军与对应预览，读取序列时保存个人返回键。GameDirector 0x78D6C0–0x78D6E0、0x78E0D4–0x78E104 将单敌末波分流。战斗副本使用普通敌军类型 1，避免误走讨伐。GamePuzzle 0x524170–0x5241A0 检查 BIG_BOSS=2 才发 useBp，普通路径 0x525130–0x525144 写 use_stamina=-1。 |
| 结果 | MyPageResult 0x5EB8A8 判断教程是否完成，未完成跳至 0x5EEBE8。0x5EEBF4–0x5EEC10 构造 INetReqBattleClr，传 b_survival=2、b_sugoroku=0，跳过 0x5EFC64 的 026。按 btlclr_json 的 area_id 匹配已生成的首战。MyPageDirector 0x5C8AC8–0x5C8AF0 仅在结果有效且 m_resultBigBoss 为真时走讨伐结算。028、108 用于[妖魔讨伐](RAID_COOP.md)，新教程不调用。 |
| 领奖 | MyPageResultFriendRequest.Start 0x5F7240–0x5F72A4 写 GIFT=8，MyPageBattle.Start 0x5B65CC–0x5B6600 进入领奖窗口。0x5B754C 识别重播并跳过领取，首次于 0x5B8888 调用 INetReqTutorialClear。请求只含身份，成功不读取正文。 |
| 物品 | MyPageBattle 0x5B8CE8 取 itm_id=22。0x5B7CEC 取教程消息 79 作为标题，0x5B7D04、0x5B7D28 取首页消息 539、540。0x5B7DAC 使用道具图标。零起算对应 tutorial_msg.txt 第 80 行及 mypage_msg.txt 第 540、541 行，实际奖品为黒の巻物。旧的第 514 行召集令状没有被该处引用。[抽取消耗规则](GUIDE_030.md#075078-黑卷抽取)与库存 22 对齐。 |

原版定位取自所提供的 Pazuani-6.3.0 ARM64 libil2cpp.so、global-metadata.dat、dump/dump.cs 和 unity-export 下 Resources/message/japanese。上述自动化验收只请求服务端。

## 首战棋盘与教学顺序

[官方玩法页](https://www.racjin.co.jp/pazani/howto/index.html)和[法米通 2013 年实测图 01](https://app.famitsu.com/20130213_128457/)说明拖动整行或整列，同色相邻四颗以上会消除。[法米通战术解说](https://app.famitsu.com/20130214_128894/)还提到连成后短时间内可以继续移动。未找到 6.3.0 首盘原图或原服波次表。以下按客户端指定手势推算一种可行布局，假设玩家每手只做箭头所示的移动。

### 取色与输入

- NewTutorialResponse 的顶层 chara_id 是初选位置 0、1、2，friendChara.char_id 才是助战的武将主键。FirstPlayDirector 0x78A208–0x78A244 在首次进入时把前者写到 user_status.chara_id，重播则使用本次选择。INetReqMyPage.callback 0x6A0E70–0x6A0EAC 覆盖首页，只有重播才把原 chara_id 写回。因此首次教程中途取得首页时仍须提供同一初选位置。
- GamePuzzle.GetStartMassType 0x51E8FC–0x51EA90 以 y、x 顺序读取 block_y 和 block_x。教程中初选 1 会互换颜色 0 和 1，初选 2 会互换 0 和 2，初选 0 保持原样。0x51EACC 只有完成值 9 进入随机翻转。下表全部使用换色前的编号，0 对应当前初选，3 为圣，4 为魔，5 为恢复。
- GamePuzzle.tutorialSequenceNew 0x53387C 读取步骤，跳表位于 0xDEB54A。输入方向和允许位移见 0x5249F8–0x524BC8。教程文本位于 tutorial/tutorial_msg.txt，第 14–30、36–42、68–76 行。坐标以左上为 (0,0)，越界从另一端绕回。只有移动会绕回，消除按上下左右相邻计算。

| 教程步骤 | 起点到终点 | 教学目标与本布局的结果 |
| --- | --- | --- |
| 6 | (4,3) → (1,3) | 整行左移三格，无消除 |
| 9 | (1,3) → (1,0) | 整列上移三格，无消除 |
| 15 | (1,0) → (4,0) | 整行右移三格，0 色四连，第一波 |
| 20 | (4,1) → (4,2) | 下移一格，0、3 色各四颗，第二波连激 |
| 25 | (5,1) → (5,2) | 下移一格，4、0 色各四颗，第三波圣属性敌人 |
| 30 | (4,3) → (4,2) | 换盘后上移一格，无消除，敌方攻击计数教学 |
| 33 | (3,1) → (1,1) | 左移两格，第二列纵向消除四颗恢复珠 |
| 40 | (3,3) → (3,1) | 上移两格，0 色十字五连，发动十文字的教学 |

### 求解与换盘

1. [服务端首盘](../src/game/tutorial_catalog.py)各行依次为 `444000 / 035343 / 321304 / 013530 / 530500`。求解时保留第三手的四格连通形状，倒推前三次位移并排除提前消除。按固定补珠表搜索第四、五手各两组四连且没有额外连锁的布局，前三次攻击均避开触发全体攻击的直线四连。[签名测试](../tests/test_tutorial_live.py)验证三种初选、前五次移动和第四手补珠后的盘面。换色前第四手结束应为 `042530 / 431404 / 342204 / 535443 / 521510`。第五手把最右列向下移动一格，同时消除主将色和魔色。
2. FallInit 0x52863C–0x528698 依据 m_newTutorialStep 选择补珠表。0x5286B0–0x5288D8 按**原消除格**从上到下、从左到右依次取补珠并换色。每列收到的珠子按取出顺序排到顶部，下方接原列未消除的珠子。若先让存留珠子下落再按空格顺序补珠，会错算第五手。原方案实测第四手后为 `042504 / 432314 / 342004 / 535243 / 524510`，第五手只有魔色四连。第一张表 m_tutorialBattleTbl1 有 23 颗，见 GamePuzzle_methods.txt 第 9487 行。当前解在前三波分别消耗 4、8、8 颗。第 28 步在 0x53425C–0x534264 把删除计数清零，改用九颗的 m_tutorialBattleTbl4。
3. GamePuzzle 0x521B84–0x521B88 推进波次。GameCockpit.StartMarch 0x7B2E98–0x7B2FBC 对比下一波 bg_id 及上一波保留的 bg_change，后者非零时进入移动类型 4。0x7AE93C 进入类型 5，0x7AE7C4–0x7AE7E8 在新教程调用 ReplaceTutorialPuzzle。四波沿用背景 1，将 bg_change 依次配置为 0、0、1、0，安排在进入第四波时换盘。
4. 替换盘由客户端持有，GamePuzzle 静态构造 0x535820–0x53584C 装入 m_newTutorialReplaceTbl，数据位于 global-metadata.dat 0x28C290。0x52B3DC–0x52B4D0 根据当前首页的初选位置换色并应用。后面三次移动以该盘为起点。服务端只下发第一张盘，不能决定客户端实际伤害和胜负。

5. GamePuzzle.tutorialSequenceNew 的第 40 步要求十字攻击。41–43 步接续 `tutorial_msg.txt` 第 74–76 行，44–45 步恢复自由操作。0x521B84 推进关卡，在 0x521D1C 检查剩余波次。模拟器用慶次郎实测四波版本在十字击破最后一敌、显示必杀说明后停留在空棋盘。测试增加第五波仍停留在 4/5，棋盘可移动，击破时点早于恢复自由操作。因此改为让第四波敌人承受必杀后继续战斗。

6. 实际阻断还涉及第三波。第 25 步在 0x5344C0 设置 `m_tutorialContinue`，0x524F68 在全灭时清除此标记。第 27 步在 0x533944 强制推进，第三波即使未被击杀也会换场。原先只把第四波生命提高到 3500，最后一击仍会停在空棋盘。修正首盘后，模拟器实测慶次郎的第五手使第三波从 1/1 降到 0/1。第四波承受十字攻击后剩 275/3500，自由操作击败后确实进入战后剧情。

## 重播从选将到返回本阵

6.3.0 的重播先发 `tutorial_init_chara_id(select_chara_no)`、`new_tutorial(cam_mode=false)`，跳过通常的 `battle_compo`。FirstPlayDirector 按 `firstTeamList` 的下标逐项插入对应的 `stockCharaList`。GameDirector 在 0x78ECDC–0x78ED20 追加空对象，0x78F774–0x78F77C 将支援放在第六格。GameCockpit.Load 在 0x7B6318 只跳过 `char_id=-1`。旧回包仅一名武将，重播会在加载 4/4 时由 0x7B6360 调到 StockChara.getModelId_NotCostumeChange，读到未初始化的参数。现在传入 0–4 和一名演示队长、四个普通编队空位，助战仍由原包填入。

PazuB 隔离服 B99replaybattle 可复现卡住。B100 在弁丸存档用菜单重选第三名五右衛門，确认 `select_chara_no=2`。从战前对白、教学滑动、必杀技列表、第四波自由战斗，打到战后对白和结算。先后收到 `adv_part_present_item_list(event_type=1)`、`useStamina(-1)`、`adv_part_present_item_list(event_type=2)`、`battle_clr`。B100taught 显示 0 両、0 经验，B100tutorialhome 回本阵。前后库存仅 ID 5 的 Lv1 弁丸，両 50001000、经验 413805 均未变化。与[问卷 A10](V63000_PLAYER_FEEDBACK.md)和[签名测试](../tests/test_tutorial_live.py)一致。

## 推断和缺口

[官方玩法页](https://www.racjin.co.jp/pazani/howto/index.html)、[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)和[法米通早期实测](https://app.famitsu.com/20130213_128457/)可区分普通合战士气与妖魔讨伐斗志。未查到同版新手发放表或重试规则。下列为本次按用户要求推断的项目行为。

- 采用一次性免费首战。存档初选与重播选将分离，符合[玩家回忆 A10](V63000_PLAYER_FEEDBACK.md)。同一场重试复用返回键，确认士气时不扣费，不发未证实的金币、经验和掉落。重播与普通关区域号相同时按最近取到的序列区分士气确认，协议没有传单场编号。
- 按教学顺序推断四波，每波一人。从排除初选的可用角色中按主键排序，第一波沿用初选主键对候选数取模，后续依次循环。第三波采用圣属性。敌军等级和攻击取 1，防御取 0，初始计数依次为 4、2、2、1。前三波生命取 1。第四波按炎对冰、冰对嵐、嵐对炎配对，避开两倍克制伤害。生命暂取 3500，按实测的 1572 点伤害给两位同色武将各留一次攻击和浮动空间。这些数值仅用于教学副本，不改变助战、玩家库存或武将定义。未查到原服具体敌军、倒计时及伤害表。
- 首战结算保存 8，重试不再推进。要求有对应教程的 START 和 END 回执、已结算首战和领奖进度后才可完成。回执表明客户端上报了事件，无法独立证明完整播放或战斗胜负。若战后回执丢失，仍须补交该回执。重播不改变已完成进度。
- 完成和发放一张黑卷由同一事务处理。原版窗口证明道具种类，单张数量按指南一次单抽推定。缺定义、使用类型冲突或余额溢出时不能完成。重复提交已完成状态不重新发放。未证实的扩容券和额外武将不发放。
- 普通关卡、活动排期和正式奖励表不能由教程推导。物语按[项目排期](STORY_V63000.md)开放。普通合战须有[独立关卡配置](BATTLE_LIVE.md)，活动按[独立日程](WEEKDAY_BATTLES.md)和[各自规则](BOARD_EVENTS.md)开放，未核实付费线路保持关闭。

## 新账号连续实测

PazuB 720×1280，Android 6.3.0 启动桥接测试包。保留模拟器的应用数据，在账号数为 0 的新建 MySQL 启动，核对 7547 条身份快照，差异为 0，未预置教学、余额、通关或武将。现场证据位于 artifacts/duo19。

- server61.log 和 B61start 记录旧设备有战斗记录时，标题前 battle_return_check 自动请求四次，HTTP 409 后出现 ERROR_CONNECTION_GAMESERVER。保留设备数据并换用修复后的空库，server61b.log 确认传入非空字符串返回键，HTTP 200 后继续账号检查和标题。另一个空库 server61c.log 在没有本地续战请求时也能创档。
- 点初选弁丸后直接 savedata_create → new_tutorial。剧情、四波免费教学、战果和 tutorial_clear → item_param → 黑卷提示 → tutorial_progress。拒绝资源下载返回标题，再进入仍出现下载提示。接受下载后进入公告及本阵，余额 1000 両，士气 20。见 B61gift2、B61base。
- 普通合战 201 / 2001 选择无助战，battleSeq 的 help_user_id 为 -1，useStamina 的 help_user_id 为本人编号。战果 100 両、20 经验、武将 21 及两件素材。返回武将后用 21 强化 5，预览与结果均为 100 両、升 1 级，余额回到 1000。见 B61clear、B61preview、B61afterSynth。
- 同账号持有 1 张妖魔符，使用后挑战 500 HP 的 Lv1 妖魔。3 斗志、无助战，个人上报 1641，战果为 10 发现点、50 伤害点、200 両、20 经验。零点助战确认后底栏武将正常。见 B61raid、B61boss、B61raidReward、B61menuCheck。
- GameCockpit 0x7B35EC、0x7B3618 从敌方 CharacterParamResponse 读取 0x78 em_money 与 0x7C em_exp，0x7B36F4–0x7B3728 乘技能倍率后累加到 ResultData 的金额与经验。教学未配置战斗收入，原本误带武将参数。B61pause 第四波显示 300/300，B61result 实际 0/0。仅将教学敌方副本两字段置零，B62verify 同一位置实测 0/0。原武将、售价、养成及战后发放未变。
- 冷启动同一账号 100000000，B63boot、B63leader、B63raid 确认余额 1200 両、弁丸 Lv2、60 讨伐点。换地址包前保存专用快照，恢复后再次登录同一账号。强敌初级与普通觉醒在无斗志时出现不足窗口，取消后均可继续，普通合战第二关已解锁。见 B63bp、B63awakeGo、B63next。这两项只验收到斗志不足取消。
- 原 SDK 桥接包的排名网页仍访问原域名，证书名称不匹配。核对现有 Pazuani-test.apk 与启动桥接包仅地址和签名不同，重新安装后 SDK 生成隔离账号 100000001，初选慶次郎，完成教学、黑卷和资源下载。B63ranking、B63pt 和 B63closed 验证排名说明及讨伐点奖励页访问项目 HTTPS，关闭后底栏正常。排名说明未展示全服名单。
- 普通关 2001 第二波休战页曾显示 100 经验，实际整关只有 20 经验。已按用户指定的[末波主敌显示规则](NORMAL_CAMPAIGN.md#休战菜单的両和经验)修复。
- 账号 100000000 的武将图鉴仍能查看已消耗的 No.021，存量仅弁丸亮起。4 封任务邮件先领 300 両，重读后批量再领 500 両，余额 1200 → 1500 → 2000。进化素材各 1 件，卖出炎丸薬后剩余 0，另一种仍为 1，余额 2001。见 B63dukan、B63mailRefresh、B63collect、B63sellConfirm。
