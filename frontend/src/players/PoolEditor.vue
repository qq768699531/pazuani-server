<script setup>
import { inject, shallowRef } from "vue";
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import GachaConfig from "./GachaConfig.vue";
import PoolPlans from "./PoolPlans.vue";

const admin = inject("admin");
const types = [
  {id: "friend", name: "好友卡池", weighted: true, fallback: "全部可用武将均等抽取",
    rule: "好友单抽和十连按权重独立抽取。"},
  {id: "box", name: "活动箱卡池", fallback: "全部可用武将",
    rule: "从名单中随机选取最多 10 人，不重复抽取。已开启的箱子在重置后使用新方案。"},
  {id: "stepup", name: "阶梯卡池", weighted: true, limit: 5, fallback: "稀有度最高的 5 人",
    rule: "最多 5 人。召唤券和订单共用进度，每第三抽只在最高稀有度的成员中按权重抽取。"},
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
  <AtlasLayout label="卡池管理" :selection="selected?.id">
    <template #list>
      <AtlasHeader title="卡池管理" unit="类型" :total="types.length" />
      <div class="atlas-list" aria-label="卡池类型">
        <button v-for="type in types" :key="type.id" class="atlas-entry text-entry"
          :aria-pressed="selected === type" @click="choose(type)">
          <strong>{{ type.name }}</strong><small>{{ type.weighted ? "权重" : "名单" }}</small>
        </button>
        <button class="atlas-entry text-entry" :aria-pressed="!selected" @click="choose(null)">
          <strong>抽卡设置</strong><small>全局及好友面板</small>
        </button>
      </div>
      <details class="small text-secondary mt-3">
        <summary>客户端类型与测试兼容说明</summary>
        <p class="mt-2">以上按服务端抽取路径划分。活动召唤使用箱子，普通订单单抽和十连共用卡池。</p>
        <p>金、银、稀有、必得、战国、奇迹、限定好友和其他阶梯页签尚未接入独立抽取。</p>
      </details>
    </template>
    <KeepAlive>
      <PoolPlans v-if="selected" :key="selected.id" :type="selected" />
      <section v-else aria-label="抽卡设置"><GachaConfig /></section>
    </KeepAlive>
  </AtlasLayout>
</template>
