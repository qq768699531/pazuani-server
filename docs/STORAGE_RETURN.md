# 待机室批量取回

检索公开资料没有查到待机室取回的通信参数。以下依据 Android 6.3.0 原包和[现有库存规则](STOCK_LIVE.md)。

1. MyPageCharaStorageRoom 在 `MyPageCharaStorageRoom_methods.txt` 第 334–335 行读取待机室的 stockCharaList，第 647–685 行构造取回列表。ARM64 0x564E40–0x564E6C 逐个读取 StockChara 的 uid、char_id 和 serial_no，传给 0x6A38AC 的构造函数。
2. `dump.cs` 第 66386–66397 行将前者声明为 UInt64，后两项为 Int32。`INetReqCharaReturnWatingRoom_methods.txt` 第 9、25–35 行将列表序列化为 chara_list 字符串发给 request_return_chara_wating_room。每行字段为 uid、chara_id 和 serial_no。原包的寄存请求使用另一种结构，不要求带 uid。
3. 服务端用武将编号与实例序号定位待机室中的武将，再核对该行的 uid 与此前返回的资源编号。uid 不能代替实例序号。整批取回共用一个事务，任何一行缺少 uid 或与所选武将不符，均拒绝并回滚。

[签名回归](../tests/test_storage_return.py)先存两名武将，再分别省略第二名的 uid 和误用第一名的 uid。修复前省略时整批取回成功，修复后两种情况均保持原库存。完整提交后两名一同回到武将列表。[容量回归](../tests/test_stock_live.py)在已满与腾出一格时提交相同的完整取回参数。
