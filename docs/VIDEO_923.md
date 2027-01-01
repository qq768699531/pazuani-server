# 原版武将编成录像

群友提供的 edba6802f51aabf98b13eafd49772feb.mp4，25.3～76.4 秒。统帅 923 级，士气 295/295，编成 1～20 队，COST 上限 351。五个位置合计为 132～200。第 16 队为 166，第 20 队为 140。

[逐卡记录](../tools/character_data/video_923.csv) 中的 model 来自头像、属性和形态对照，level 是画面当前等级，special 是本地必杀技编号。第 3 队第 2 位（42）、第 4 队第 5 位（30）和第 5 队主将（32，神送り）存在相似形态，分别保留候选 7573/7370、1233/1252、7712/7577。未将装备、觉醒或队伍合计反推为基础属性。

64.9 秒的「揚心流の夏休み」为氷七星，No.6335，满级 90，COST 34。HP 3346（+9450）、攻击 3723（+12552）、回复 1442（+479）。神送り为全体 400%，另显示 +252%。反撃の名人LV5、黒たぬき寄せ盃LV3 可见，未显示反击概率。原有觉醒资料按图鉴 6335 记载同名三级能力和 +5、+15、+35 门槛。按画面将这组资料关联到模型 9140。现有目录中 9140 对应 6392，6335 对应「講道館四天王・山下義韶」，缺少后者真实编号的直接证据。

## 士气原图

[2 级 15](https://truth.bahamut.com.tw/s01/201804/2f3533750add5356b0fa06909e1da1fc.PNG)、[7 级 18](https://truth.bahamut.com.tw/s01/201309/0220be215c5b4f2bca29152062abedf7.JPG)、[102 级 65](https://truth.bahamut.com.tw/s01/201607/d49008349040201777d5f6d93008eda5.JPG)、[149 级 88](https://truth.bahamut.com.tw/s01/201701/3bf09b64446cfaa7282caacc2eefe952.PNG)、[156 级 92](https://truth.bahamut.com.tw/s01/201605/0cbda2f721a5614281474bda9de6b9fa.PNG)、[227 级 121](https://truth.bahamut.com.tw/s01/201601/8603fbca2a0d4a59499b9e2274ad101f.PNG)、[235～236 级 123](https://truth.bahamut.com.tw/s01/201601/0c5c12f61e04357ca9b15fa93c7ae4be.PNG)、[325 级 145](https://truth.bahamut.com.tw/s01/201704/913641e9bd1e97f9fa39d575af02e90f.PNG)。

士气、COST 的分段位置和更高等级的延伸均为用户同意的拟合。录像只能确认 923 级这个点。群友回忆约 185 级能编入五张七星，未明确卡组。

## 关服前的两张独立截图

[QS的LYL 的图片收藏帖](https://www.bilibili.com/opus/1055816013510082568) 中，两张图均未显示客户端版本。日期取评论时间。

| 原图 | 统率力 | 士气 | 统率力 UP まで あと | 斗志 |
| --- | ---: | ---: | ---: | --- |
| [2026-01-09 13:21 探索休止](https://i1.hdslb.com/bfs/new_dyn/f2aac08770194e04092863d8379198f33546885973346613.jpg) | 904 | 290/290 | 1,274,485 | 三火 |
| [2026-01-12 23:47 阶梯抽卡休止](https://i1.hdslb.com/bfs/new_dyn/558d87278abb82843243569f37a5a4503546885973346613.png) | 920 | 523/294 | 1,653,696 | 三火另标 +3 |

920 级的水蓝色分子已超过分母。截图没有显示溢出的来源、扣除顺序或储存上限。

## 统率力经验的证据与误差

v63000 ARM64 的 MyPageCockpit.UpdateParam（0x5C1AE8～0x5C1B24）以累计经验和前后两个端点计算水位。「あと」是 pl_nextexp 减累计经验再加一。MyPageResult.ApplyLevelUp2GlobalData（0x5E9F48、0x5E9FC8）在超过端点时升级，并沿用旧端点作为新的 pl_beforexp。因此截图数字只给出了整级需求的下界。

除上列原图外，还核对了 [5 级余 211](https://truth.bahamut.com.tw/s01/201710/18f097981527730943c77edc8626d37b.PNG)、[12 级余 864](https://truth.bahamut.com.tw/s01/201809/b9c8f7099fb2067ce5234816994dc434.PNG)、[62 级余 13,343](https://truth.bahamut.com.tw/s01/201605/c23606bf2cacbbfd7d82506950245f40.PNG)、[82 级余 31,649](https://truth.bahamut.com.tw/s01/201604/f1f621edcd02ed32091e65c87caa875e.PNG)、[160 级余 197,535](https://truth.bahamut.com.tw/s01/201607/4b7c43bd3379d7b673ab7d5a2167e24b.JPG)、[752 级余 45,037](https://truth.bahamut.com.tw/s01/201805/1e2d0aed804df4ee5abfd53395f654a4.PNG)。

保留前四级旧值，在该假设下选能覆盖 160 级及以前样本的最小整数二次修正系数。用原客户端已知进度对照圆形水位，估读 904 级约 76.5%、920 级约 70%，据此拟合后段。分段点和曲率均为推算，水面有波动，缺少同级起点和升级瞬间的连续记录。各点约束见[经验回归](../tests/test_numeric_rules.py)。

同帖的[武将面板](../tools/character_data/event_cards.csv)按形态列出原图、满级三围、COST、必杀技对应的 em_geo、普通与觉醒能力。最初から是该招募条件下的描述，部分招募附送觉醒值，空栏表示图中未标注。未据此推定通用的零觉醒或后续觉醒门槛。
