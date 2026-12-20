<script setup>
import { computed, inject, onMounted, onUnmounted, ref } from "vue";
import { useDraftPrompt } from "./shared/useDraftPrompt.js";

const admin = inject("admin"), path = "/admin/api/chara-boost";
const modes = {normal_stage: "普通关卡", bigboss_stage: "讨伐", survival_stage: "生存", tough_enemy_stage: "强敌"};
const rows = ref([]), saved = ref("[]"), revision = ref(null), characters = ref([]);
const current = ref(0), row = computed(() => rows.value[current.value]);
const search = ref(""), filter = ref(""), busy = ref(false), error = ref("");
const now = ref(0), dirty = computed(() => JSON.stringify(rows.value) !== saved.value);
const prompt = "武将加成有未保存的修改，放弃修改吗？";
useDraftPrompt(dirty, prompt);
const names = computed(() => new Map(characters.value.map(c => [c.id, c.name])));
function matches(id, text) {
  return (id + " " + names.value.get(id)).toLowerCase().includes(text.trim().toLowerCase());
}
const choices = computed(() => characters.value.filter(c => c.id === row.value?.chara_id || matches(c.id, search.value)));
function display(seconds) {
  return new Date(seconds * 1000).toISOString().slice(0, 19);
}
function state(item) {
  if (!item.start_date || !item.end_date) return "待填写";
  if (now.value < Date.parse(item.start_date + "Z")) return "未开始";
  return now.value < Date.parse(item.end_date + "Z") ? "生效中" : "已结束";
}
function add() {
  rows.value.push({chara_id: "", start_date: "", end_date: "", atk_rate: "",
    ...Object.fromEntries(Object.keys(modes).map(key => [key, false]))});
  current.value = rows.value.length - 1;
  search.value = filter.value = "";
}
function remove() {
  rows.value.splice(current.value, 1);
  current.value = Math.max(0, current.value - 1);
  search.value = filter.value = "";
}
function serialize() {
  const result = [];
  for (const [index, item] of rows.value.entries()) {
    const {chara_id, atk_rate} = item;
    const start_date = Date.parse(item.start_date + "Z") / 1000;
    const end_date = Date.parse(item.end_date + "Z") / 1000;
    function fail(message) {
      current.value = index;
      search.value = filter.value = "";
      throw new Error("第 " + (index + 1) + " 项：" + message);
    }
    if (!names.value.has(chara_id)) fail("请选择武将");
    if (!Number.isInteger(start_date) || !Number.isInteger(end_date) || start_date < 0 ||
        start_date >= end_date || end_date > 2147483647) fail("请检查起止时间和客户端时间范围");
    if (!Number.isFinite(Math.fround(atk_rate)) || !(Math.fround(atk_rate) > 1)) fail("攻击倍率必须大于 1");
    if (!Object.keys(modes).some(key => item[key])) fail("请至少选择一种玩法");
    if (result.some(r => r.chara_id === chara_id && r.start_date < end_date && start_date < r.end_date))
      fail("同一武将的生效时间不能重叠");
    result.push({...item, start_date, end_date});
  }
  return result;
}
let timer, disposed = false;
async function sync(save = false) {
  if (busy.value || (!save && dirty.value && !confirm(prompt))) return;
  error.value = "";
  busy.value = true;
  if (save) admin.definitionBusy.value = true;
  try {
    const data = save ? await admin.post(path, {rows: serialize(), expected: revision.value}) : await admin.request(path);
    if (disposed) return;
    const selected = row.value;
    const index = selected ? data.rows.findIndex(item => item.chara_id === selected.chara_id &&
      item.start_date === Date.parse(selected.start_date + "Z") / 1000) : -1;
    rows.value = data.rows.map(r => ({...r, start_date: display(r.start_date), end_date: display(r.end_date)}));
    characters.value = data.characters;
    revision.value = data.revision;
    saved.value = JSON.stringify(rows.value);
    current.value = index >= 0 ? index : 0;
    filter.value = search.value = "";
    now.value = data.now * 1000;
    const offset = now.value - Date.now();
    clearInterval(timer);
    timer = setInterval(() => { now.value = Date.now() + offset; }, 1000);
    if (save) admin.status.value = "武将加成已保存";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
    if (save) admin.definitionBusy.value = false;
  }
}
onMounted(() => sync());
onUnmounted(() => {
  disposed = true;
  clearInterval(timer);
});
</script>

<template>
  <div class="layout character-workspace">
    <section>
      <div class="d-flex align-items-center gap-2 mb-3 flex-wrap">
        <h2 class="me-auto mb-0">武将加成</h2>
        <button class="btn btn-outline-secondary" :disabled="busy" @click="sync()">重新读取</button>
        <button class="btn btn-outline-primary" :disabled="busy || revision === null" @click="add">新增</button>
        <button class="btn btn-primary" :disabled="busy || !dirty" @click="sync(true)">保存全部</button>
      </div>
      <p class="form-hint">全服生效，不限持有。共 {{ rows.length }} 项{{ dirty ? " · 有未保存修改" : "" }}</p>
      <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
      <input class="form-control form-control-sm" type="search" v-model="filter" placeholder="按武将 ID 或名称查找加成" aria-label="查找加成">
      <ul>
        <template v-for="(item, index) in rows" :key="index">
          <li v-if="matches(item.chara_id, filter)">
            <button class="btn" :class="index === current ? 'btn-primary' : 'btn-light'"
              @click="current = index; search = ''">
              {{ index + 1 }} · {{ item.chara_id }} {{ names.get(item.chara_id) || '待选择' }}
              <span class="float-end">{{ state(item) }}</span>
              <small class="d-block">{{ item.start_date.replace('T', ' ') }} {{ item.atk_rate ? '× ' + item.atk_rate : '' }}</small>
            </button>
          </li>
        </template>
      </ul>
      <p class="form-hint" v-if="!rows.length && revision !== null">当前没有加成活动。</p>
    </section>
    <section v-if="row">
      <h2>编辑加成 · {{ current + 1 }}</h2>
      <fieldset :disabled="busy">
        <label>查找武将<input type="search" v-model="search" placeholder="武将 ID 或名称"></label>
        <label>武将<select v-model="row.chara_id">
          <option disabled value="">请选择武将</option>
          <option v-if="row.chara_id && !names.has(row.chara_id)" disabled :value="row.chara_id">{{ row.chara_id }} · 已不可用</option>
          <option v-for="c in choices" :key="c.id" :value="c.id">{{ c.id }} · {{ c.name }}</option>
        </select></label>
        <div class="d-flex flex-wrap gap-3">
          <label>开始时间（UTC）<input type="datetime-local" step="1" v-model="row.start_date"></label>
          <label>结束时间（UTC，不含）<input type="datetime-local" step="1" v-model="row.end_date"></label>
        </div>
        <label>攻击倍率（大于 1）<input type="number" step="any" v-model.number="row.atk_rate"></label>
        <fieldset class="mt-3">
          <legend>适用玩法</legend>
          <label class="choice" v-for="(title, key) in modes" :key="key">
            <input type="checkbox" v-model="row[key]">{{ title }}
          </label>
        </fieldset>
        <button class="btn btn-outline-danger" @click="remove">删除此项</button>
      </fieldset>
    </section>
    <section v-else-if="revision !== null">
      <h2>活动安排</h2><p>点击「新增」选择武将、有效时段和适用玩法。时间按 UTC 填写，同一武将的时段不能重叠。</p>
    </section>
  </div>
</template>
