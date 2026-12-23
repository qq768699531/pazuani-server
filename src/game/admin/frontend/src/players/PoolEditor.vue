<script setup>
import ResourcePicker from "../shared/ResourcePicker.vue";
import { computed, inject, onMounted, onUnmounted, ref } from "vue";
import { api } from "./api.js";
import TextAtlas from "../shared/TextAtlas.vue";
import PoolPlans from "./PoolPlans.vue";

const admin = inject("admin");
const special = {name: "特赏卡池", weighted: true,
  rule: "客户端只展示前 5 人，抽取使用完整名单。各特赏池独立计数。召唤券和订单共用进度，每第三抽只在最高稀有度的成员中按权重抽取。"};
const tabs = [
  ["gold", "金券"], ["silver", "银券"], ["black", "黑券"], ["wonder", "神符"],
  ["rare", "普通常驻单抽"], ["rare_10", "普通常驻十连"], ["absolute", "必得"],
  ["sengoku", "战国"], ["sengoku10", "战国十连"], ["limited_friend", "限定好友"],
].map(([id, label]) => ({
  id, name: label + "卡池", weighted: true,
  rule: id === "limited_friend" ? "开放时在好友页展示，普通好友名单不变。"
    : id === "rare" || id === "rare_10" ? "普通常驻单抽与十连共用名单和权重，开放时间和开关分别设置。"
    : label.endsWith("十连") ? "每次按本页权重独立抽取 10 次。" : "按本页权重抽取。",
}));
const fixed = [
  {id: "friend", name: "好友卡池", weighted: true,
    rule: "免费次数仅用于单抽，十连按 10 次计费。"},
  {id: "box", name: "活动箱卡池",
    rule: "从名单中随机选取最多 10 人，不重复抽取。已开启的箱子在重置后使用新名单。"},
  {id: "medal", name: "幻玉池", weighted: true,
    rule: "消耗幻玉，按权重抽取，可重复获得。与活动箱、强敌幻玉池共用入口，开放时间不可重叠。"},
  {id: "tough_medal", name: "强敌幻玉池", weighted: true,
    rule: "消耗强敌幻玉，按权重抽取，可重复获得。与活动箱、幻玉池共用入口，开放时间不可重叠。"},
  ...tabs,
  {id: "boss", name: "指定首领卡池", weighted: true,
    rule: "目标须在名单内。每次按权重抽取一名武将，可重复获得。抽中目标时获得首领。"},
  {id: "paid", name: "普通订单卡池", weighted: true,
    rule: "普通模拟订单的单抽和十连共用权重。"},
];
const fields = {id: {label: "UID"}, name: {label: "名称"},
  cost: {label: "消耗"},
  meta: {label: "方式", icons: true, choices: {"权重": "权重", "名单": "名单"}},
  state: {label: "状态", icons: true, choices: {"已启用": "已启用", "已关闭": "已关闭"}}};
const kinds = ref([]), current = ref(""), busy = ref(false), error = ref("");
const rosterBusy = ref({});
const creating = ref(false), title = ref(""), kind = ref("stepup");
const now = ref(0);
let offset = 0, timer;
function syncTime(seconds) {
  now.value = seconds;
  offset = seconds - Math.floor(Date.now() / 1000);
}
const rosterKey = id => id === "rare_10" ? "rare" : id;
const types = computed(() => kinds.value.map(({kind: id, title, enabled, ends_at, cost}) => {
  const base = fixed.find(row => row.id === id) || special;
  return {...base, id, cost, name: title ? title + " · " + base.name : base.name,
    state: enabled && (ends_at == null || now.value < ends_at) ? "已启用" : "已关闭",
    roster: rosterKey(id), meta: base.weighted ? "权重" : "名单"};
}));
const available = computed(() => fixed.filter(t => !types.value.some(row => row.id === t.id)));
const rosters = computed(() => [...new Set(types.value.map(t => t.roster))]);
const selected = computed(() => types.value.find(t => t.id === current.value));
function choose(id) {
  if (current.value !== id) admin.navigate(() => { current.value = id; });
}
function configured(id, {values, server_time, cost, closed = []}) {
  for (const other of kinds.value) if (closed.includes(other.kind)) other.enabled = false;
  syncTime(server_time);
  const item = kinds.value.find(t => t.kind === id);
  if (item) Object.assign(item, {cost, title: values.title, enabled: values.enabled, ends_at: values.ends_at});
}
function cleared(roster) {
  for (const item of kinds.value) if (rosterKey(item.kind) === roster) item.enabled = false;
}
async function refresh(payload) {
  busy.value = true;
  error.value = "";
  try {
    let next = current.value;
    if (payload) {
      const result = await admin.post(api.gachaKinds, payload);
      if (payload.delete) {
        kinds.value = kinds.value.filter(t => t.kind !== payload.delete);
      } else {
        next = result.kind;
        kinds.value.push(result);
        title.value = "";
        kind.value = "stepup";
        creating.value = false;
      }
    }
    const list = await admin.request(api.gachaKinds);
    syncTime(list.server_time);
    kinds.value = list.kinds;
    current.value = kinds.value.some(t => t.kind === next) ? next
      : kinds.value.find(t => t.kind === "friend")?.kind ?? kinds.value[0]?.kind ?? "";
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
function remove(id) {
  if (confirm(`确定删除「${selected.value.name}」(${id})？此操作无法撤销。`))
    admin.navigate(() => refresh({delete: id}));
}
onMounted(() => {
  refresh();
  timer = setInterval(() => { now.value = Math.floor(Date.now() / 1000) + offset; }, 1000);
});
onUnmounted(() => clearInterval(timer));
</script>

<template>
  <p v-if="error" class="alert alert-danger" role="alert">{{ error }}
    <button class="btn btn-sm btn-outline-danger" @click="refresh()">刷新</button>
  </p>
  <form v-if="creating" class="d-flex gap-2 align-items-center flex-wrap mb-2" @submit.prevent="admin.navigate(() => refresh({kind, title}))">
    <ResourcePicker kind="pool" label="新卡池类型" :value="kind"
      :choices="[{value: 'stepup', name: '独立特赏卡池'}, ...available.map(v => ({value: v.id, name: v.name}))]"
      @choose="kind = $event" />
    <input v-model.trim="title" aria-label="新卡池名称" placeholder="卡池名称" required maxlength="100" class="form-control w-auto">
    <button class="btn btn-primary" :disabled="busy || !title">创建卡池</button>
    <button type="button" class="btn btn-outline-secondary" @click="creating = false">取消</button>
  </form>
  <TextAtlas title="卡池管理" unit="卡池" prefix="pool" placeholder="卡池名称或 ID"
    :fields="fields" :entries="types" :selection="current" :busy="busy" empty="暂无卡池，请新增卡池" @select="choose">
    <template #actions>
      <button class="btn btn-sm btn-outline-primary" :disabled="busy || creating" @click="creating = true">新增卡池</button>
      <button class="btn btn-sm btn-outline-danger" :disabled="busy || creating || !selected || rosterBusy[selected.roster]"
        @click="remove(selected.id)">删除卡池</button>
    </template>
    <KeepAlive v-for="id in rosters" :key="id">
      <PoolPlans v-if="selected?.roster === id" :type="selected" @configured="configured" @cleared="cleared" @busy="(roster, value) => rosterBusy[roster] = value" />
    </KeepAlive>
  </TextAtlas>
</template>
