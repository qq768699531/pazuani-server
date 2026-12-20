<script setup>
import ResourcePicker from "./shared/ResourcePicker.vue";
import { computed, inject, onMounted, ref } from "vue";
import { useDraftPrompt } from "./shared/useDraftPrompt.js";

const admin = inject("admin"), path = "/admin/api/login-rewards";
const labels = {money: "两", anitama: "魂玉", friend: "友情点"};
const rewards = Object.entries(labels).map(([value, name]) => ({value, name}));
const month = ref(new Date().toISOString().slice(0, 7));
const days = computed(() => {
  const [year, m] = month.value.split("-").map(Number);
  return new Date(Date.UTC(year, m, 0)).getUTCDate();
});
const rows = ref([]), saved = ref("[]"), revision = ref(null), busy = ref(false), error = ref("");
const dirty = computed(() => JSON.stringify(rows.value) !== saved.value);
const prompt = "登录奖励有未保存的修改，放弃修改吗？";
useDraftPrompt(dirty, prompt);
const valid = row => row.kind in labels && Number.isInteger(row.amount) && row.amount > 0 && row.amount <= 2147483647;
const ready = computed(() => rows.value.filter(valid).length);

async function sync(save = false, target = month.value) {
  if (busy.value || !target || (!save && dirty.value && !confirm(prompt))) return;
  busy.value = true;
  error.value = "";
  if (save) admin.definitionBusy.value = true;
  try {
    const data = save ? await admin.post(path, {month: target, rows: rows.value, expected: revision.value})
                      : await admin.request(path + "?month=" + encodeURIComponent(target));
    month.value = data.month;
    rows.value = data.rows;
    saved.value = JSON.stringify(data.rows);
    revision.value = data.revision;
    if (save) admin.status.value = target + " 登录奖励已保存";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
    if (save) admin.definitionBusy.value = false;
  }
}
function switchMonth(event) {
  const target = event.target.value;
  event.target.value = month.value;
  sync(false, target);
}
function create() {
  rows.value = Array.from({length: days.value}, () => ({kind: "", amount: ""}));
}
function fill() {
  for (const row of rows.value) if (!row.kind && row.amount === "") Object.assign(row, rows.value[0]);
}
function clear() {
  if (confirm("清空后需保存才会停发本月奖励，已领取记录不变。继续吗？")) rows.value = [];
}
onMounted(() => sync());
</script>

<template>
  <section class="login-rewards">
    <div class="d-flex align-items-center gap-2 flex-wrap mb-2">
      <h2 class="me-auto mb-0">登录奖励</h2>
      <input type="month" class="form-control w-auto" aria-label="奖励月份" :value="month"
             :disabled="busy" @change="switchMonth">
      <button class="btn btn-outline-secondary" :disabled="busy" @click="sync()">重新读取</button>
      <button class="btn btn-primary" :disabled="busy || !dirty || ready !== rows.length" @click="sync(true)">保存整月</button>
    </div>
    <p class="text-secondary">UTC 每月 1 日重置。完成教程后每天可领一次，按当月领取次数排列，漏登不重置。保存后对全服生效。</p>
    <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
    <fieldset :disabled="busy || revision === null">
      <div v-if="!rows.length" class="border rounded p-4 text-center">
        <p>{{ month }} {{ dirty ? "保存后将停止发放" : "尚未配置奖励" }}</p>
        <button class="btn btn-outline-primary" @click="create">配置 {{ days }} 天</button>
      </div>
      <template v-else>
        <div class="d-flex gap-2 align-items-center flex-wrap mb-3">
          <strong class="me-auto">已填写 {{ ready }} / {{ days }} {{ dirty ? " · 未保存" : "" }}</strong>
          <button class="btn btn-sm btn-outline-primary" :disabled="!valid(rows[0])" @click="fill">用首项填充空白</button>
          <button class="btn btn-sm btn-outline-danger" @click="clear">清空当月</button>
        </div>
        <p class="small">两和魂玉超限时整份转邮件，邮件领取尚未开放。友情点发至上限，仍计签到。</p>
        <div class="reward-grid">
          <div v-for="(row,i) in rows" :key="i" class="d-flex align-items-center gap-2 border rounded p-2">
            <span class="text-nowrap">第 {{ i+1 }} 次</span>
            <ResourcePicker kind="item" :label="'第'+(i+1)+'次奖励'" :value="row.kind"
                            :choices="rewards" :disabled="busy" @choose="row.kind = $event" />
            <input v-model.number="row.amount" type="number" min="1" max="2147483647" step="1"
                   class="form-control form-control-sm" placeholder="数量" :aria-label="'第'+(i+1)+'次数量'">
          </div>
        </div>
      </template>
    </fieldset>
  </section>
</template>

<style scoped>
.login-rewards { padding: 1rem; overflow: auto; min-height: 0; }
.reward-grid { display: grid; gap: .6rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 285px), 1fr)); }
.reward-grid .resource-picker { flex: 1; min-width: 8rem; }
.reward-grid input { min-width: 5rem; width: 32%; }
</style>
