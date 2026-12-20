<script setup>
import { inject, shallowRef } from "vue";
import TextAtlas from "../shared/TextAtlas.vue";
import PoolPlans from "./PoolPlans.vue";

const admin = inject("admin");
const steps = ["阶梯卡池", "阶梯二卡池", "阶梯三卡池"].map((name, index) => ({
  id: index ? "stepup" + (index + 1) : "stepup", name, weighted: true, limit: 5,
  rule: "每个页签独立计数。召唤券和订单共用进度，每第三抽只在最高稀有度的成员中按权重抽取。",
}));
const tabs = [
  ["gold", "金"], ["silver", "银"], ["black", "黑"], ["wonder", "奇迹"],
  ["rare", "稀有"], ["rare_10", "稀有十连"], ["absolute", "必得"],
  ["sengoku", "战国"], ["sengoku10", "战国十连"], ["limited_friend", "限定好友"],
].map(([id, label]) => ({
  id, name: label + "卡池", weighted: true,
  rule: id === "limited_friend" ? "开放时在好友页展示，普通好友方案不变。"
    : label.endsWith("十连") ? "每次按本页权重独立抽取 10 次。" : "按本页权重抽取。",
}));
const types = [
  {id: "friend", name: "好友卡池", weighted: true,
    rule: "好友单抽和十连按权重独立抽取。"},
  {id: "box", name: "活动箱卡池",
    rule: "从名单中随机选取最多 10 人，不重复抽取。已开启的箱子在重置后使用新方案。"},
  ...steps,
  ...tabs,
  {id: "boss", name: "指定首领卡池",
    rule: "仅允许指定名单中的武将。好友点和订单均直接获得指定目标。"},
  {id: "paid", name: "普通订单卡池", weighted: true,
    rule: "普通模拟订单的单抽和十连共用权重。"},
];
const fields = {id: {label: "卡池 ID"}, name: {label: "名称"},
  meta: {label: "方式", choices: {"权重": "权重", "名单": "名单"}}};
const entries = types.map(({id, name, weighted}) => ({id, name, meta: weighted ? "权重" : "名单"}));
const selected = shallowRef(types[0]);
function choose(id) {
  const type = types.find(row => row.id === id);
  if (selected.value !== type) admin.navigate(() => { selected.value = type; });
}
</script>

<template>
  <TextAtlas title="卡池管理" unit="卡池" prefix="pool" placeholder="卡池名称或 ID"
    :fields="fields" :entries="entries" :selection="selected.id" @select="choose">
    <KeepAlive>
      <PoolPlans :key="selected.id" :type="selected" />
    </KeepAlive>
  </TextAtlas>
</template>
