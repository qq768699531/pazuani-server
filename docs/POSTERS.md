# 多角色海报与攻略表

[官网](https://www.racjin.co.jp/pazani/)与补充报道的[来源页](../backend/account/character_sources.json)（poster_pages）共 75 个，关联 [140 张活动图](../backend/account/character_sources.json)（poster_urls）。[逐形态复核表](../backend/account/character_sources.json)（panels）以客户端模型号为键，poster 是资料清单内的图片索引。单图内按人物分开核对星星、文字、立绘和数值区域，兼用客户端缩略图特征点、外形、配色和同一进化链。背景和描边推断的属性、相邻立绘和推断数值均为待核实资料。Cost 100 不代表官方确认。

- 早期[海报表](../backend/account/character_sources.json)（posters）中六项缺失的 Cost 参照同版公告 18、23、28 的组合，标记 estimatedCost。后续以对应形态截图为准。[ホロケウカムイ](https://www.4gamer.net/games/177/G017713/20200501043/SS/011.jpg)和[紅鏡緋色 SingVer](https://www.4gamer.net/games/177/G017713/20190920050/SS/014.jpg)分别确认为 20 和 24。
- BGs（bernardily）的[双六表](https://forum.gamer.com.tw/C.php?bsn=23829&snA=222)、[加护表](https://forum.gamer.com.tw/C.php?bsn=23829&snA=223)和[合战表](https://forum.gamer.com.tw/C.php?bsn=23829&snA=224)分别提供 30、36、130 个编号。[技能资料](../backend/account/character_sources.json)（guides）按号合并后有 189 条，保留所有出处。加护表有 34 个独立新增编号，No.5072 和 6673 另见合战表。表格没有 Cost 列，属性按底色推定。常时与三个觉醒栏保留原顺序、空位和明示门槛。No.4626、4627 的岛津贵久记录与探索表冲突，不能按进化顺序移到其他编号。
- 仅将已找到立绘依据的条目写入武将定义。按已核对的图鉴号移入目标模板，原模板保留为替换后的占位项。No.4311 至 4313 依据 No.4310 的同角色连续立绘、星级与技能成长推定。其他未确认关联的表格资料保留待核。技能仅关联同名同级或补入文字定义，未知倍率不自行拟定。
- 仓库根目录设置 `$env:PYTHONPATH="backend/account;backend;."` 后执行 `python tools/restore_posters.py` 预览。加 `--apply` 备份并事务写入。针对已导入探索表和 X 资料的定义库，按唯一模型和既有条目核对。不会启动服务器或写入玩家存档。

## 按海报版式复核

旧的 character_sources.json#/posters 和 character_sources.json#/supplement 保留作迁移基线。按既有顺序完成导入后执行 `python tools/complete_characters.py` 预览，追加 `--apply` 在备份和事务中按 character_sources.json#/panels 纠正关联。来源页使用复核表，poster 和 skillPoster 均指向原链接索引。以下为待核实处理，版面推断有待游戏截图验证。

- split 依照左右立绘分栏。左侧保留进化前 Cost 和下方能力、觉醒能力。右侧只绑定右栏明示的技能和满级 HP、攻击、回复，statsFrom 记录旧数值来源模型。进化前误填数值仅在仍与旧导入值一致时恢复模板。100 是模板占位。海报没有标明进化后的技能时不推算等级。
- stages 按各阶段独立星级、能力和数值读取。明确为同角色的形态按 sharedFrom 共用必杀。合体或不同角色不跨角色传播。
- shadow 只有进化预告或剪影，数值保留给有星级的形态。card 为独立奖励卡。ability 按各角色旁的说明读取。list 只列出名字和星级。重复出现两个能力标签且没有注明觉醒时，第二条仅作 otherAbility 展示。未标门槛不补造觉醒条件。新建文字技能不代表全部战斗效果已还原。
- 18 空斬激、19 海斬激、20 [天突](https://www.4gamer.net/games/177/G017713/20211112007/SS/002.jpg)保留原枚举、图形和倍率。仅对共享库中未改动的默认名使用已核实的写法。

首批 134 个链接按索引复核。下列重复、节选或再版海报共用前面的代表编号，逐角色只列相关来源。星级 0 表示海报未确认，保留模板。

- 4 ← 9，7 ← 10，8 ← 11、24，3 ← 12、17、20，1 ← 13、16，2 ← 14、19、22、27，5 ← 15、18、21、26，6 ← 25、29。
- 51 ← 54，53 ← 55、56、57，62 ← 64，63 ← 65，69 ← 70，71 ← 72，88 ← 90，91 ← 92、95，108 ← 110。

## 旧活动与详情截图

复查原有 135 张图（含内嵌登录图）后，补入南梦宫前四期独立入口、[十周年](https://www.racjin.co.jp/pazani/chara/10year/index.html)、[2014 年联动](https://www.racjin.co.jp/pazani/news/20140224.html)和 [WANDER CROWN 第三期](https://www.4gamer.net/games/177/G017713/20161110025/)。后者通过同期报道确认两位武将及其能力。十周年四名角色按活动图与官方帖文核对，未推定星级、完整称号或编号。部分[旧公告](https://web.archive.org/web/20130815044334id_/http://www.racjin.co.jp/pazani/news.html)只留下失效的图片链接，仍缺讨伐战等 13 个详情大图，不能据此确认历史活动已经全部收齐。

- [シャクレルプラネット](https://www.racjin.co.jp/pazani/chara/syakureru_planet/index.html)有 6 个五星形态与 5 个六星剪影。[五星版面](https://www.racjin.co.jp/pazani/chara/syakureru_planet/sengoku_syakureru_main.jpg)确认カプセル徳川家康的满级 HP、攻击和回复为 2061、2135、253。没有将五星三围沿用到六星。
- 29 张武将详情图通过 detailImage 单列。27 张给出 Lv1，另两张给出 Lv30 满级。待核实处理仅在模板上限小于已知初始值时将上限抬到初始值。资料页仅显示有依据的端点。截图明示无必杀、无能力的チェリー味用空技能和无图形必杀表示，后者用 em_geo 0 属待核实处理。
- `number` 记录 19 个已采用的画面图鉴号。调号时同步更新 `book_no`，保留角色 ID、模型和存档。另 7 张图以 `conflictNumber` 保留待核编号。[ラーメン狼](https://www.4gamer.net/games/177/G017713/20210428009/SS/011.jpg)与[レゴシ](https://www.4gamer.net/games/177/G017713/20210108013/SS/001.jpg)均显示 No.4475。其余 5 个编号已有具名对象。不同形态的冲突不能靠文件名、相邻编号或推算差值解决。
- しまねっこ的[2013 年游戏画面](https://truth.bahamut.com.tw/s01/201309/1964c4d0beba47e46b8beab970ad03f7.PNG)显示 No.828，与 FC2 旧号相同。[2020 年详情画面](https://www.4gamer.net/games/177/G017713/20200313023/SS/004.jpg)显示 No.824。两张图中的四星、Cost 8、最高 Lv45、初始三围 429 / 154 / 174 一致。模型 5023 采用较新的 No.824，[旧图记录](../backend/account/character_sources.json)（screens）保留 No.828 并以 `currentNumber` 指向现用编号。

## 技能说明

337 个形态中，228 个有技能记录，共 228 个常时栏与 187 个觉醒栏。另有 4 条 otherAbility 只在来源页展示。其余 109 个形态中仅チェリー味明确无能力，108 个暂无独立技能依据。

[技能说明表](../backend/account/character_sources.json)（poster_skills）按名称和等级去重。325 项有同级海报或详情图依据，使用日文概述。其中[登用の達人LV5 的详情图](https://truth.bahamut.com.tw/s01/201607/d2c6321a79b5b132caf11e7f3531a156.PNG)明确记载了达摩掉落提升（極）。38 项只提供同系列技能的待核实概述，inferred 标记推定，basedOn 指向参照条目。未将推测的强度、倍率、概率和解锁条件写成正式效果。资料中的觉醒门槛不参与技能导入。

按常时、各觉醒栏原顺序关联。新建技能按[技能类型表](../backend/account/character_sources.json)（skill_types）关联客户端枚举。仅补唯一同名同级且为空的说明，保留既有文字和效果参数。wikiName 记录六个单独核实的 FC2 异写。技能名有实质差异时保留各自版本，例如武者ピョン吉的详情截图另列「火の力 LV1」，没有据此替换海报技能。

## 原图字段复核

最终执行 `python tools/restore_character_reference.py --apply` 时，按模型读取 `supplement.images` 中的活动海报和合成截图。已核对的海报、攻略表和补录图片逐槽补齐。攻略表还需图鉴号、名称和星级一致。保留其他来源已写入的技能。仅补录画面明确标注的槽位，未显示的槽位不据此清空。觉醒值只进入独立玩法配置，未显示上限的 Lv 数字不当作最大等级。

- [小野小町三形态](https://x.com/RacjinTweet/status/592509716711899136)分别标出常时 LV1、LV2、LV3。美姫第一觉醒为炎の円陣 LV3。FC2 No.1710 的芹沢鴨与现有模型 2012 不同，暂不套用其数值，不据海报改号。
- [八周年](https://x.com/RacjinTweet/status/1296630613424975872)的沖田宗次郎明确常时为无，斥候の達人 LV1 位于第一觉醒。[儿童节](https://x.com/RacjinTweet/status/1383967348709683206)和八周年各有三项分级觉醒。
- [巴哈 228](https://forum.gamer.com.tw/C.php?bsn=23829&snA=228)的闇弾正・松永久秀＋截图可见两个觉醒槽，第三槽未入镜。軍監・水野勝成＋、軽装歩兵・北条泰時、島津貴久＋的合成画面只补 Cost。
- 海报 67、96 的常时技能等级紧邻五星标记，六星预告未另标技能。海报 6 的白音カン Normal 与加护表 No.4160 的名称、星级、属性、常时和第一觉醒相符，按同形态补录其余觉醒，编号冲突仍保留。武者ピョン吉按详情截图采用火の力 LV1。
