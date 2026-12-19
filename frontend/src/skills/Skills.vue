<script setup>
import { libraries } from "./api.js";
import { computed, inject, onMounted, ref } from "vue";
import { unsigned } from "../context.js";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";

const props = defineProps({kind: {type: String, default: "skill"}});
const api = libraries[props.kind];
const label = props.kind === "skill" ? "普通技能" : "必杀技";
const examples = ref({});
const admin = inject("admin"), records = ref([]), effects = ref([]), indexes = ref({skill: [], special: []});
const source = ref(""), identifier = ref(""), busy = ref(false);
const missing = ref([]), names = ref([]), symbols = ref({}), specials = ref([]), query = ref("");
function typeName(record) {
  if (record.kind === "special") return specials.value[record.param.em_geo - 1]?.name || "";
  const index = record.param.em_cnattypeid - 1;
  return [names.value[index], examples.value[index] && "资料例名 " + examples.value[index], symbols.value[index]].filter(Boolean).join(" · ");
}
const filtered = computed(() => records.value.filter(row =>
  [row.id, row.name, row.description, typeName(row),
    row.kind === "special" ? specials.value[row.param.em_geo - 1]?.symbol : ""].join(" ").toLowerCase().includes(query.value.trim().toLowerCase())));
const visibleEffects = computed(() => {
  if (!query.value.trim()) return effects.value;
  const ids = new Set(filtered.value.map(row => row.id));
  return effects.value.filter(effect => effect.references.some(id => ids.has(id)));
});
async function addPresets() {
  if (busy.value || admin.definitionBusy.value || !missing.value.length) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  if (!confirm(`补齐 ${missing.value.length} 种测试兼容技能？将新增独立效果，保留已有配招。`)) return;
  busy.value = admin.definitionBusy.value = true;
  try {
    await admin.post(api.presets, {expected: missing.value});
    await load();
    admin.status.value = "技能已补齐，可在武将页配置";
  } catch (error) { admin.status.value = error.message; }
  finally { busy.value = admin.definitionBusy.value = false; }
}
async function load() {
  const result = await admin.request(api.records);
  records.value = result.records.filter(row => row.kind === props.kind);
  effects.value = (result.effects || []).filter(row => row.kind === props.kind);
  examples.value = result.skill_examples || {};
  indexes.value = result.indexes;
  missing.value = result.missing_skills || [];
  names.value = result.skill_names || [];
  symbols.value = result.client_symbols?.PuzzleSkillType || {};
  specials.value = result.special_rules || [];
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
  return record.kind === "skill" ? indexes.value.skill.includes(record.param.em_cnattypeid - 1) :
    indexes.value.special.includes(record.param.em_geo - 1);
}
async function copy() {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    const record = records.value.find(row => `${row.kind}:${row.id}` === source.value);
    if (!record || !canCopy(record)) throw new Error("请选择可复制的" + label);
    const id = unsigned(identifier.value, "新记录 ID");
    if (!confirm(`确定从记录 ${record.id} 创建记录 ${id}？新记录共用原效果定义。`)) return;
    busy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.copy, {id, kind: record.kind, source_id: record.id, expected: record.revision});
    await load();
    admin.status.value = label + "记录已新增";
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
    await admin.post(api.remove, {id: record.id, kind: record.kind, expected: record.revision});
    await load();
    admin.status.value = label + "记录已删除";
  } catch (error) { admin.status.value = error.message; }
  finally { busy.value = false; admin.definitionBusy.value = false; }
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <section class="skill-workspace">
    <h2>{{ label }}记录</h2>
    <p v-if="kind === 'skill'">技能预设采用测试兼容参数。原版配招与部分触发条件尚未确认，请在分配前核对共享效果。</p>
    <p v-else>名称按必杀图形显示，属性由武将决定。第 16 至 20 种暂用片假名标音。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" :disabled="busy" @click="admin.navigate(load)">刷新</button>
    <fieldset :disabled="busy"><legend>复制{{ label }}记录</legend>
      <label>来源 <select v-model="source"><option value="">请选择</option>
        <option v-for="record in records.filter(canCopy)" :key="`${record.kind}:${record.id}`" :value="`${record.kind}:${record.id}`">
          {{ record.kind === "skill" ? "普通技能" : "必杀" }} #{{ record.id }} {{ typeName(record) }} {{ record.name }}
        </option>
      </select></label>
      <label>新记录 ID <input v-model="identifier" type="number" min="0" max="2147483647"></label>
      <button class="btn btn-outline-primary btn-sm" type="button" :disabled="busy" @click="copy">确认新增</button>
      <p>复制沿用原效果；存在玩家数据、抽卡历史或定义引用时禁止删除。</p>
    </fieldset>
    <button v-if="kind === 'skill' && missing.length" class="btn btn-outline-primary" type="button" :disabled="busy"
      @click="addPresets">补齐 {{ missing.length }} 种缺失技能</button>
    <label>查找{{ label }} <input type="search" v-model="query" placeholder="记录 ID、名称、说明或枚举名"></label>
    <p v-if="!filtered.length">没有匹配记录</p>
    <div class="skill-records">
      <SkillRecord v-for="record in records" v-show="filtered.includes(record)" :type-name="typeName(record)" :key="`${record.kind}:${record.id}`" :record="record" :disabled="busy"
        @saved="record.revision = $event" @delete="remove(record)" />
    </div>
    <div class="skill-effects">
      <h3>共享效果定义</h3>
      <SkillEffect v-for="effect in effects" v-show="visibleEffects.includes(effect)" :key="`${effect.kind}:${effect.id}`" :effect="effect" :disabled="busy"
        @saved="effectSaved" />
    </div>
  </section>
</template>
