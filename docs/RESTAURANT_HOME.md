# 008 饭屋首页

本次仅开放 `request_restaurant_home.php`。072 详情、073 喂食、074 退出与 009 战斗编队仍关闭。首页不使用测试喂食配置，也不发放满腹奖励。

## Android v63000 依据

以下方法位于 `Pazuani-6.3.0/evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps`，地址对应同版 ARM64 `il2cpp-input/libil2cpp.so`。

- `INetRestaurantHome_methods.txt` 第 9–53 行使用回调 160，通用会话字段外写入布尔值 `is_realtime_countdown_end`，解析为 `RestaurantHomeParam`。主页在 0x5A04D8–0x5A04F8 把实时倒计时结束标志传入构造函数。
- `MyPageHomeMenuTop_methods.txt` 第 1438–1489、1994–2075、3031–3202 行读取日期、倒计时开关、活动标志和衰减动画标志。0x5A068C–0x5A06E8 解析 `server_date` 后按同年月日构造 23:59:59，0x5A0708–0x5A072C 控制倒计时显示。计时归零后客户端会标记刷新。
- 0x5A05B4–0x5A05D4 先保存 `manpuku_rate`，再减去 `reduce_gauge_rate`，以 0 为下限作为动画目标。因此回包必须给出扣减前的数值和实际降幅。两者均按 0 到 1 表示。

## 用户确认的项目规则

- 存档和第一队队长实例必须存在。缺失返回 409，不创建饭屋状态。标志缺失或类型错误返回 400。首次饱腹为 0，未配置活动时 `is_event=false`。
- 使用 UTC 日历，`server_date` 格式为年-月-日 时:分:秒。进出饭屋或喂食重置 `meal.day`。首页只记录访问时间与倒计时结束标志，标志本身不决定扣减或奖励。结算后饱腹大于 0 且当天未进出饭屋或喂食时，`is_count_down=true`。
- 每完整漏过一个日期扣 20 个百分点，最低 0。首页以 `meal.decay_through` 记录已处理到的日期，最多结算到昨天。与 `meal.day` 取较新者计算，避免后续查询、进饭屋或战斗重复扣减。没有任一日期记录时无法证明曾漏过哪一天，首次查询不追扣。
- 例：周一用餐后为 70%，周二只显示倒计时。周三首次刷新在同一事务中存入 50%，返回 0.7、0.2 和 `is_reduce_gauge=true`。同日重试返回 0.5、0 和 false。断线可能漏看动画，重试不再扣减。写入失败则整笔回滚。

规则沿用[项目指南](GUIDE_030.md)并经用户确认。客户端不能证明原服时区、扣减比例或服务端记账方式。
