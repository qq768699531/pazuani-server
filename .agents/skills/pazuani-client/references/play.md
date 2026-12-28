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

## 留证

记录操作前余额、每关金额、结算页余额、返回后余额和实际业务码。首次发现末关 `DATABASE_NO_RESOURCE` 时，HTTP 仍为 200。检查 `battle_clr` 的实发入口号和服务端当前进度，详见[生存战记录](../../../../docs/SURVIVAL_EXIT.md)。后续遇到同名弹窗，仍要先定位本次失败请求。
