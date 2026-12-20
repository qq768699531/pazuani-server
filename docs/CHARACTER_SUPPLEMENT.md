# 合照与进化形态补录

在基础资料、X 图鉴和海报导入完成后，从仓库根目录设置 PYTHONPATH 包含 backend/account、backend 和仓库根目录。执行 `python tools/complete_characters.py` 预览，追加 `--apply` 备份并提交定义库事务。无需启动服务。

character_sources.json#/supplement 的 quests 和 guides 以图鉴号为键，值是立绘模型。前者参照 character_sources.json#/quest 和 character_sources.json#/post_matches，未列在后者的配对按图标、同组立绘与连续进化形态推断。后者使用 character_sources.json#/guides 的属性、技能和解锁门槛。换图不改图鉴号或玩家记录。models 按模型编号补录，只有模型的资料不能证明当前占位图鉴号就是原版编号。

以下推断仅用于测试兼容，不能当作原版定值。

- post 对应设计组 X 帖文，poster 对应 character_sources.json#/poster_urls。合照中按排和左右顺序核对，部分属性据边框颜色判断。provisional 是原帖暂称。
- parent 是进化前的模型。进化形态沿用角色名或去掉过去标记，名称和继承属性待核对。seriesNo 表示参照同组图鉴号推测星级。evolutionStars 是公告的进化上限，仅对选定形态推定星级。
- estimatedCost 仅在本批选定的五星 Cost 18 进化组中按同类六星估算为 23。其余缺失值保留数据库原值，默认 100 不代表已查证。未推算必杀倍率或战斗数值。
