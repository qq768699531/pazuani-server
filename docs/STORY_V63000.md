# v63000 剧情定义与核验

服务从定义数据库的同级目录读取 UTF-8 文件 `story_v63000.json`。默认位置为 `runtime/story_v63000.json`。文件包含两个必填数组，`parts` 保存关卡与事件的关联，`characters` 保存剧情角色查询的对照数据。缺少文件时，普通剧情目录为空。教程映射沿用定义库的 `tutorial_stories`。

## 数据来源与边界

客户端 `MyPageBattle.Update` 在 0x5B80E4 读取选中关卡的 `adv_part_id`，在 0x5B80FC 读取区域的 `area_id`。`request_adv_part_data.php` 的响应提供实际播放的 `advPartId`。客户端在 0x5BAB70 检查开场条件，在 0x5B8810 检查战后事件。随后 `EventPlayTask` 可用返回的 `advPartId` 和默认区域 -1 再次查询。

资源 XML 的 `MessageFile` 可以证实脚本引用。脚本目录、资源名和编号顺序都不能确定原服关卡、事件配对及开放条件。录入时应逐项保留原始响应，并用已确认的服务器配置或对应请求记录补充条件。缺少依据时应留空整个条目，避免用猜测补齐字段。请勿把会话、签名、设备信息或其他玩家标识放入定义。

## parts 数组

每条记录对应一次关卡与区域的剧情查询。关卡可包含多个区域，按配置顺序展示。所有编号均为整数。

| 字段 | 来源与含义 |
| --- | --- |
| `stage_info` | `request_mypage_stage.php` 的单条 `StageInfo`，保留原始字段，包括正数 `stage_id`、`stage_name` 和可为 0 的 `adv_part_id`。 |
| `area_info` | `request_mypage_area.php` 的单条 `AreaInfo`，包含正数 `area_id`、`area_name`、`area_consumption`、`num_battle`。 |
| `response` | `AdvPartDataResponse` 的六个整数字段，分别为 `advPartId`、`area_id`、`top_event_id`、`start_event_id`、`end_event_id`、`home_event_id`。区域须与 `area_info` 一致。 |
| `requires` | 显式前置回执数组。教程完成后，满足所有前置回执才能查询。空数组表示没有额外前置回执。 |
| `completion` | 显式完成回执数组。非空且全部满足时，区域显示已完成。空数组不会自动标记完成。 |
| `home_stock` | 布尔值。为真时须有正数 `home_event_id`，解锁后进入首页待播列表，直到收到该剧情的 HOME 回执。 |
| `acquired_chara_ids` | 可选。明确关联该关卡的武将 ID 数组。缺失时不产生武将获取提示。 |
| `area_param` | 可选。仅用于开场预览，保留对应的原始区域数据。剧情定义不提供战斗扣费或结算规则。 |

每条回执使用 `[advPartId, event_type]`。客户端事件类型 0、1、2、3 分别对应 TOP、START、END、HOME。正数 `response.advPartId` 及查询键 `(stage_info.adv_part_id, area_info.area_id)` 各自唯一。查询键与回执编号可以不同。已播放记录按存档隔离，查询不生成回执。

`request_adv_part_chara_get.php` 使用客户端传入的 `chara_id_list`。0x6C0530 和 0x6C0540 分别调用 `ToJson` 与 `Write(string)`。服务按请求顺序匹配当前持有且明确关联可用关卡的武将，按武将与关卡去重，成对返回 `stageNameList` 和 `charaNameList`。无匹配时 `isAdvPartGet` 为假，两个数组均为空。不会把关卡奖励 `get_item_id`、剧情角色号或模型号当作武将关联。

## characters 数组

每条记录把 `request_chara_name_model_id_list.php` 的请求字段 `chara_id_list` 和同次响应的 `nameList`、`modelIdList`、`rarityList` 放在同一个对象内。请求列表允许 JSON 字符串或整数数组，四列须等长并按原顺序一一对应。模型取客户端原始索引，服务在内部转换资源编号，返回时再转换一次。剧情角色配置只应用于该查询接口，不写入图鉴或库存。对同一剧情角色的冲突定义会被拒绝。

## 资源审计

在仓库根目录运行以下 PowerShell 命令。

```powershell
$env:PYTHONPATH="backend/account;backend;."
python tools/audit_story.py "../pazuani-decompile/Pazuani-6.3.0/evidence/unity-recovery/unity-export/ExportedProject/Assets/Resources/event"
```

审计读取导出 XML、TXT、运行资源包与配置，不写数据库。可用 `--runtime` 指定其他运行目录。报告把教程和调试脚本单列。若存在缺失资源、未分配脚本、配置中未知的事件或缺少剧情角色对照，工具返回非零退出码。角色统计涵盖画面和对话窗口中的正数引用。资源齐全仍需核实原服剧情配置和客户端实际播放。
