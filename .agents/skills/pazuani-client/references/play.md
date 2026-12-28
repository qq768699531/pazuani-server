# Android 6.3.0 操作与判定

以下路径来自已有桥接测试包的隔离服实测。先读[环境与快照](android-validation.md)。命令以 PowerShell 为例，分步执行。每次从 `adb devices` 选定本轮测试设备，不要默认使用列表中的第一台。

## 启动和采集

```powershell
adb devices
$serial = "emulator-5568"  # 示例，替换为本轮已核对的测试设备序列号
$package = "jp.mbga.a12010716.lite"
adb -s $serial shell getprop sys.boot_completed
adb -s $serial shell wm size
adb -s $serial shell cmd package resolve-activity --brief $package
```

确认设备启动完成、测试服可达且解析结果为对应组件后，按需启动。若要保留当前画面，直接截图。

```powershell
adb -s $serial shell am start -n "$package/.KunitoriActivity"
```

使用二进制输出保存 PNG，避免旧版 PowerShell 重定向损坏图片。以下函数在仓库根目录定义，脚本中变量沿用当前会话。若使用专用 ADB 服务端口，在所有 adb 调用中统一加入 `-P` 和端口号。

```powershell
function Save-PazuaniFrame([string]$Step) {
    $folder = "artifacts/client-check"
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $path = Join-Path $folder "$(Get-Date -Format yyyyMMdd-HHmmss-fff)-$Step.png"
    python -c "import pathlib,subprocess,sys; d=subprocess.check_output(['adb','-s',sys.argv[1],'exec-out','screencap','-p']); assert d.startswith(bytes.fromhex('89504e470d0a1a0a')); pathlib.Path(sys.argv[2]).write_bytes(d)" $serial $path
    if ($LASTEXITCODE -ne 0) { throw "截图失败，请检查设备和 ADB 连接" }
    (Resolve-Path -LiteralPath $path).Path
}
Save-PazuaniFrame "before"
```

查看图片后按需选择一个动作。坐标使用截图原始像素。先设置实际观察到的坐标变量。示例中的滑动时长为操作样例。

```powershell
adb -s $serial shell input tap $x $y
```

```powershell
adb -s $serial shell input swipe $x1 $y1 $x2 $y2 350
```

转场结束后执行 `Save-PazuaniFrame "after"`。比较两张截图，并只读本次操作后新增的日志。遇到通信错误先保留弹窗、时间、最后一条成功请求和第一条异常请求。需要时按游戏进程过滤 logcat，避免采集其他应用内容。

## 已走通的生存战路径

下表适用于教学已完成的隔离存档。请求名省略 `request_` 前缀和 `.php` 后缀。各行只列关键请求，登录奖励、教学提示和续战检查会因存档而异。

| 看到的页面 | 操作 | 成功标志或检查点 |
| --- | --- | --- |
| 标题页 | 等中央出现「スタート」提示再点。避开「再ダウンロード」 | 出现本阵或公告。若出现恢复提示，先判断本次是否验证续战 |
| 公告与本阵 | 公告加载后点「閉じる」，等角色、余额和入口出现 | 记下余额、士气、经验。可在此保存入口快照 |
| 本阵 | 点「イベント」，按画面关闭首次说明 | 出现「イベント合戦」，日志有 mypage_stage |
| 活动列表 | 找生存战横幅，按当前活动名称确认，不按列表序号点击 | survival、user_item。入口缺失先核对活动配置和时间 |
| 课程 | 点显示消耗的「中級」课程，避开下方报酬预览 | battle_friend_list，进入「助っ人選択」 |
| 助战 | 关闭引导，点「助っ人無し」或本次指定助战，再点「選択する」 | 出现「武将編成確認」。核对队伍和总大将 |
| 出战确认 | 点一次「戦場へ行く」 | survival_event_start、battle_compo、user_item、chara_boost_data、useStamina。等敌人入场和棋盘稳定 |
| 战斗 | 按下节滑动并观察敌方 HP | 「勝利」后等待 survival_area_clear。仅看到胜利字样不足以确认已记录奖励 |
| 续关选择 | 看清本关金额。继续选「次の戦場に進む」，查看明细选「獲得アイテムの確認」 | 续关发下一条 survival_event_start，检查剩余 HP、敌方和士气 |
| 主动撤退 | 选「戦術的撤退」，确认窗点「はい」 | 到达战果页。只结算已过关両，核对已过关数和通关次数 |
| 末关与战果 | 等加载和动画结束，记录金额、经验和每页明细。点明细右箭头翻页，点「OK」返回 | 先刷新 mypage 等数据，再依次 battle_clr、mission_update_battle_param、survival_user_update |
| 友情点与返回 | 若出现说明，先关闭说明，再确认「フレンドポイント清算」 | 检查 mypage、support_bonus、num_stock_chara 和返回后的实际余额。按当前存档确认是否有助战奖励 |

## 消珠操作

1. 实测棋盘为 6 列、5 行。用左上与右下格子的中心定位，横向中心间距等于横向差除以 5，纵向中心间距等于纵向差除以 4。不要把系统状态栏或黑边计入棋盘。
2. 观察己方可用属性，优先让能攻击的颜色在同一行或列形成至少四连。找到差一颗的目标位置，从其垂直方向拖入同色珠。整行或整列都会随拖动移动。手指从格心开始，沿单轴滑到目标格心。
3. 例如某行第 2、3、4 格均为蓝色，第 5 格上方有蓝珠，可把第 5 列的这颗蓝珠向下滑一格。只在当前画面满足条件时使用。每次滑动后重新识别盘面，等连锁、敌方动作和 HP 更新结束。不要复用上一盘的操作序列。
4. 若是教学，先按[教学步骤](../../../../docs/FIRST_PLAY.md)核对手势限制。若是冷启动或加载问题，回到未预热的环境单独验证。

## 局部识图与连续操作

在仓库根目录运行以下离线工具，需 Pillow。仅校准过 720×1280 的 6.3.0 画面。工具只读 PNG，不触发输入。先将 $frame 和 $reference 设为当前截图和已核对的参考图路径。

```powershell
$tools = ".agents/skills/pazuani-client/scripts"
python "$tools/board.py" $frame --target B
python "$tools/button.py" $frame $reference 360 677
```

- board.py 读取 30 个格心，输出五行颜色和一步建议。R、B、G、Y、P、H 对应红、蓝、绿、黄、紫、心。按队伍属性选色。评分考虑横纵四连和一次铺垫，不预测落珠。已确认在战斗中且连续两帧棋盘一致时才执行手势，每步重新识别。限定每批步数，盘面未变、出现教学、弹窗、转场或无建议时停止。
- 已核对的路径可按状态连续重放。button.py 比较按钮中心和周围区域，示例为武将页觉醒入口。还要核对页面标题、弹窗和预期请求，通用 OK 无法区分页面。首次引导可能只遮住半个列表。出现差异、超时或未确认的消耗时停下看整屏。

## 妖魔、养成与断线

- 本阵「メニュー」第三项「妖魔討伐戦」。底栏为探索时仍可进入。点「妖魔討伐に行く」，选列表的「討伐に行く」，核对 HP 和斗志倍率。实测选 1 斗志、无助战，经过 bigboss_top、bigboss_list、bigboss_ready、battle_friend_list、bigboss_battleSeq 和 useBp。胜利后等讨伐点动画结束，点 OK 后检查友情点确认和返回。见[妖魔记录](../../../../docs/RAID_COOP.md)。
- 底栏「武将」→「覚醒合成」。首次可能连续出现两条说明。选主将，点「素材選択」，选未锁定同名副本，再点「決定」。核对觉醒增量、槽位、费用和素材数，点「合成開始」。若有确认，核实素材再点「はい」。检查动画后的前后对比和返回后的库存。可开槽时实发 grace_synth。普通「強化合成」选同属性足轻走 synth，可能直接播放动画。见[养成记录](../../../../docs/AWAKENING_SLOTS.md)。
- 生存战确认首关奖励，等第二关敌人可操作后强停测试包，重新启动核对续战。再强停并仅推进隔离服时钟，核对标题、主页补发和再次读取。未过期重开从第二关右上角手掌进入休战菜单，选择「諦める」后仔细阅读放弃提示，仅在隔离测试档执行。与关间「戦術的撤退」分开记录。

## 混合觉醒与曜日合战

- 「覚醒合成」同一批选可用狸和同名副本，分别核对觉醒增量和加护槽。开槽时查看 grace_synth 的完整素材顺序。点动画下方绿色 OK 后，比较页上方为新数值，下方为旧数值。再从「強化合成」升到 LvMAX，进入「進化合成」，先核对两种素材和费用。实测按「合成開始」会直接扣费。首次出现「初見参」后还要回编成检查总大将。
- 从本阵中央「イベント」进活动列表，底栏最右可能是探索。选「曜日限定合戦」后按当天属性、难度和士气核对，助战确认后点「戦場へ行く」。跨波时敌人消失、出现「戦場 n/N」或「激！」浮字，先等画面稳定再读盘。board.py 只在两步内完全无法消珠时再向前搜索一步。消珠后必须按新盘重算。
- 末波战果等金额和掉落图标稳定再点 OK。首次友情点说明和下层结算各有 OK，分开确认。返回列表后重读库存。见[活动记录](../../../../docs/CHALLENGE_BATTLES.md)。

## 双端妖魔好友协战

两台模拟器按序列号分别操作，先确认是两个已互为好友的隔离账号。两边从本阵进入妖魔讨伐，A 选自己的妖魔并点「応援要請」。看到「要請中」后，B 退到讨伐主页重新点「討伐に行く」刷新列表。重名时核对 ready 的 uid、finder_id 和 lv，不能只认行号。各自选斗志和助战武将，核对 battleSeq 的 helper_id 与 use_bp，再看 useBp。

- 要验证全员到账，先让 A 造成非致命伤害并停在战果页，B 再击败。B 提交 result 后立即查两份账，再让 A 点 OK。棋盘识别选队伍可攻击的颜色，动画或棋盘不完整时停止连线。
- 要验证迟到，双方先进入同一目标的棋盘。等 A 的 result 已落账，再让 B 打完。等战果数字停止滚动，核对 B 的新增奖励和返回主页后的累计值。support_bonus 单独核对。
- B 在列表和出战确认页分别保存快照。只回退 B，保留服务端终态，分别验证旧列表 ready 和旧编队 battleSeq。击败应显示「討伐済」，逃跑应显示「妖魔逃走」。过期测试只推进隔离服时钟。见[双端记录](../../../../docs/RAID_COOP.md)。

## 留证

记录操作前余额、每关金额、结算页余额、返回后余额和实际业务码。首次发现末关 `DATABASE_NO_RESOURCE` 时，HTTP 仍为 200。检查 `battle_clr` 的实发入口号和服务端当前进度，详见[生存战记录](../../../../docs/SURVIVAL_EXIT.md)。后续遇到同名弹窗，仍要先定位本次失败请求。
