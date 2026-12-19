<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import { unsigned } from "../context.js";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";

const admin = inject("admin"), records = ref([]), effects = ref([]), indexes = ref({skill: [], special: []});
const source = ref(""), identifier = ref(""), busy = ref(false);
async function load() {
  const result = await admin.request(api.skills);
  records.value = result.records;
  effects.value = result.effects || [];
  indexes.value = result.indexes;
}
function effectSaved(effect, result) {
  effect.values = result.values;
  effect.revision = result.revision;
  for (const record of records.value) {
    if (record.kind !== effect.kind || !(record.id in result.skill_revisions)) continue;
    record.revision = result.skill_revisions[record.id];
    for (const [key, value] of Object.entries(result.values)) record.param[key] = Number(value);
  }
}
function canCopy(record) {
  return record.kind === "skill" ? [56, 57].includes(record.param.em_cnattypeid) :
    indexes.value.special.includes(record.param.em_geo - 1);
}
async function copy() {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    const record = records.value.find(row => `${row.kind}:${row.id}` === source.value);
    if (!record || !canCopy(record)) throw new Error("请选择可复制的技能或必杀");
    const id = unsigned(identifier.value, "新记录 ID");
    if (!confirm(`确定从记录 ${record.id} 创建记录 ${id}？新记录共用原效果定义。`)) return;
    busy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.skillCopy, {id, kind: record.kind, source_id: record.id, expected: record.revision});
    await load();
    admin.status.value = "技能记录已新增";
  } catch (error) { admin.status.value = error.message; }
  finally { busy.value = false; admin.definitionBusy.value = false; }
}
async function remove(record) {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  if (!confirm(`确定删除记录 ${record.id}？`)) return;
  try {
    busy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.skillDelete, {id: record.id, kind: record.kind, expected: record.revision});
    await load();
    admin.status.value = "技能记录已删除";
  } catch (error) { admin.status.value = error.message; }
  finally { busy.value = false; admin.definitionBusy.value = false; }
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <section class="skill-workspace">
    <h2>技能与必杀记录</h2>
    <p>可修改本地名称、说明和原始效果协议值；游戏效果及有效组合尚未验证。修改会影响引用该记录的武将。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" :disabled="busy" @click="admin.navigate(load)">刷新</button>
    <fieldset :disabled="busy"><legend>复制技能或必杀记录</legend>
      <label>来源 <select v-model="source"><option value="">请选择</option>
        <option v-for="record in records.filter(canCopy)" :key="`${record.kind}:${record.id}`" :value="`${record.kind}:${record.id}`">
          {{ record.kind === "skill" ? "普通技能" : "必杀" }} #{{ record.id }} {{ record.name }}
        </option>
      </select></label>
      <label>新记录 ID <input v-model="identifier" type="number" min="0" max="2147483647"></label>
      <button class="btn btn-outline-primary btn-sm" type="button" :disabled="busy" @click="copy">确认新增</button>
      <p>复制沿用原效果；存在玩家数据、抽卡历史或定义引用时禁止删除。</p>
    </fieldset>
    <div class="skill-records">
      <SkillRecord v-for="record in records" :key="`${record.kind}:${record.id}`" :record="record" :disabled="busy"
        @saved="record.revision = $event" @delete="remove(record)" />
    </div>
    <div class="skill-effects">
      <h3>共享效果定义</h3>
      <SkillEffect v-for="effect in effects" :key="`${effect.kind}:${effect.id}`" :effect="effect" :disabled="busy"
        @saved="effectSaved" />
    </div>
  </section>
</template>
