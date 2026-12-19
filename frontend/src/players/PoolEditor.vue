<script setup>
import { inject, shallowRef } from "vue";
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import PoolPlans from "./PoolPlans.vue";

const admin = inject("admin");
const steps = ["阶梯卡池", "阶梯二卡池", "阶梯三卡池"].map((name, index) => ({
  id: index ? "stepup" + (index + 1) : "stepup", name, weighted: true, limit: 5,
  fallback: "稀有度最高的 5 人",
  rule: "每个页签独立计数。召唤券和订单共用进度，每第三抽只在最高稀有度的成员中按权重抽取。",
}));
const tabs = [
  ["gold", "金"], ["silver", "银"], ["black", "黑"], ["wonder", "奇迹"],
  ["rare", "稀有"], ["rare_10", "稀有十连"], ["absolute", "必得"],
  ["sengoku", "战国"], ["sengoku10", "战国十连"], ["limited_friend", "限定好友"],
].map(([id, label]) => ({
  id, name: label + "卡池", weighted: true, fallback: "全部可用武将均等抽取",
  rule: id === "limited_friend" ? "开放时在好友页展示，普通好友方案不变。"
    : label.endsWith("十连") ? "每次按本页权重独立抽取 10 次。" : "按本页权重抽取。",
}));
const types = [
  {id: "friend", name: "好友卡池", weighted: true, fallback: "全部可用武将均等抽取",
    rule: "好友单抽和十连按权重独立抽取。"},
  {id: "box", name: "活动箱卡池", fallback: "全部可用武将",
    rule: "从名单中随机选取最多 10 人，不重复抽取。已开启的箱子在重置后使用新方案。"},
  ...steps,
  ...tabs,
  {id: "boss", name: "指定首领卡池", fallback: "允许全部可用武将",
    rule: "仅允许指定名单中的武将。好友点和订单均直接获得指定目标。"},
  {id: "paid", name: "普通订单卡池", weighted: true, fallback: "全部可用武将均等抽取",
    rule: "普通模拟订单的单抽和十连共用权重。"},
];
const selected = shallowRef(types[0]);
function choose(type) {
  if (selected.value !== type) admin.navigate(() => { selected.value = type; });
}
</script>

<template>
  <AtlasLayout label="卡池管理" :selection="selected.id">
    <template #list>
      <AtlasHeader title="卡池管理" unit="类型" :total="types.length" />
      <div class="atlas-list" aria-label="卡池类型">
        <button v-for="type in types" :key="type.id" class="atlas-entry text-entry"
          :aria-pressed="selected === type" @click="choose(type)">
          <strong>{{ type.name }}</strong><small>{{ type.weighted ? "权重" : "名单" }}</small>
        </button>
      </div>
      <details class="small text-secondary mt-3">
        <summary>客户端类型与测试兼容说明</summary>
        <p class="mt-2">以上按服务端抽取路径划分。旧版普通订单单抽和十连共用卡池。</p>
        <p>新增页签默认关闭，请配置后启用。稀有和战国的单抽、十连分别维护。金、银、黑、奇迹和限定好友免费测试抽取。</p>
      </details>
    </template>
    <KeepAlive>
      <PoolPlans :key="selected.id" :type="selected" />
    </KeepAlive>
  </AtlasLayout>
</template>
