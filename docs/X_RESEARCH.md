# X 武将资料采集

在仓库根目录运行 `python tools/character_posts.py`，读取 [官方帖子清单](character_posts.txt)，将正文、发布时间、原帖地址、图片地址和图片保存到 `runtime/x-research`。打开 index.html 可检索和核对，index.json 供后续处理。再次运行会复用完整记录，失败的链接会打印到控制台并返回非零退出码。

## 批量采集

运行 `python tools/character_posts.py --illustrations --pages 19`，按账号逐页读取 [设计组](https://buhitter.com/author/racjin_pazani) 和 [公司](https://buhitter.com/author/RacjinTweet) 的公开插画索引。页数是每个账号的上限。此模式无需令牌，只使用后台 HTTP 请求。索引可能不完整，正文和日期来自第三方卡片，discovery 保留索引页地址。按原帖 ID 合并清单并复用缓存，清单中未被索引覆盖的链接走普通查询。可用 --models 同时生成客户端立绘对照。

characters.json 按来源列出设计组介绍中的名称，未标注的字段留缺。attribute 为明示属性，stars 是起始星级，evolutionStars 是公告提到的进化星级。provisional 表示暂名。合照按正文顺序列出，不能据此断定每张图的人物位置。

[立绘候选表](character_artwork.json) 以帖子 ID 和原文名称定位。用客户端缩略图和公告图做 SIFT 特征比对，检查几何一致性，再结合单人图、明确的从左到右顺序或人工核对判断。相似形态仍可能混淆。candidateModel 是测试兼容候选，不能作为图鉴 No.。新增帖子只自动提取介绍，模型需另行比对。图片与检索页保存在运行目录，不更改玩家状态或武将定义。

## 增补来源

在 X 搜索 `from:RacjinTweet パズあにクエスト filter:images` 或 `from:racjin_pazani 武将名 filter:images`，把武将名换成日文名。传入一个或多个公开帖子链接，或保存为 UTF-8 文本后运行 `python tools/character_posts.py links.txt`。只识别这两个账号，按帖子 ID 去重。

已有 X 全量历史搜索权限时，可设置环境变量 X_BEARER_TOKEN 并使用 `python tools/character_posts.py --search "パズあにクエスト" --pages 1`。该选项访问 [X 历史搜索](https://docs.x.com/x-api/posts/search/introduction)，每页最多 100 条，可能计费。默认清单模式不使用令牌。

[X oEmbed](https://docs.x.com/x-for-websites/oembed-api) 用于核对公开原帖链接，第三方 FxTwitter 解析正文和图片地址，只向它发送公开账号和帖子 ID。图片仅从 pbs.twimg.com/media/ 读取。缓存供资料核对，不随项目提交。链接失效或来源不可用时保留缺口。

## 图鉴比对

[比对表](character_post_matches.json) 的键为探索表 No.，模型号来自对照客户端立绘与官方图，属于测试兼容候选。活动图可能展示进化后形态或多名武将，正文中提到的名称不一定对应主图。仅原图明确给出数值时记录星级、Cost、满级三围和必杀。部分帖只提供活动横幅。已安装后台预览依赖和客户端资源时，在 PowerShell 中设置 `$env:PYTHONPATH="backend/account;backend;."`，再运行 `python tools/character_posts.py --models` 生成模型对照图。若输出目录中存在对应的 `model-模型号.png`，预览页会将它列在来源图之前。采集器不会写入游戏数据库。
