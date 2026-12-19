<script setup>
import { computed, inject, onMounted, ref } from "vue";
import { libraries } from "./api.js";
import { api as characterApi } from "../characters/api.js";
import PreviewImage from "../characters/PreviewImage.vue";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";

const props = defineProps({kind: {type: String, default: "skill"}});
const special = props.kind === "special";
const label = special ? "必杀" : "技能";
const api = libraries[props.kind];
const admin = inject("admin");
const data = ref({}), records = ref([]), effects = ref(new Map());
const busy = ref(false), error = ref("");
const search = ref(""), matches = ref([]), selected = ref(null);
const list = ref(null), detail = ref(null);
const pageSize = 10, page = ref(1), jump = ref(1);
const pages = computed(() => Math.max(1, Math.ceil(matches.value.length / pageSize)));
const rows = computed(() => matches.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const effect = computed(() => effects.value.get(selected.value?.id));
const missing = computed(() => data.value.missing_skills || []);

function network(row) {
  return special ? row.param.em_geo : row.param.em_cnattypeid;
}
function typeName(row) {
  const index = network(row) - 1;
  return special ? data.value.special_rules?.[index]?.name : data.value.skill_names?.[index];
}
function symbol(row) {
  const index = network(row) - 1;
  return special ? data.value.special_rules?.[index]?.symbol : data.value.client_symbols?.PuzzleSkillType?.[index];
}
function choose(row) {
  selected.value = row;
  if (detail.value) detail.value.scrollTop = 0;
}
function showPage(number, preferred) {
  page.value = jump.value = Math.min(pages.value, Math.max(1, number));
  choose(rows.value.find(row => row.id === preferred) || rows.value[0] || null);
  if (list.value) list.value.scrollTop = 0;
}
function go(number) {
  if (!Number.isInteger(number) || number < 1 || number > pages.value) {
    jump.value = page.value;
    return;
  }
  admin.navigate(() => showPage(number));
}
function filter(value, number = 1, preferred) {
  const term = value.trim().toLowerCase();
  matches.value = records.value.filter(row => !term ||
    [row.id, row.name, row.description, typeName(row), symbol(row),
      data.value.skill_examples?.[network(row) - 1]].join(" ").toLowerCase().includes(term));
  showPage(number, preferred);
}
function searchFor(value) {
  search.value = value;
  admin.navigate(() => filter(value));
}
async function load() {
  busy.value = true;
  error.value = "";
  try {
    data.value = await admin.request(api.records);
    records.value = data.value.records.filter(row => row.kind === props.kind);
    effects.value = new Map((data.value.effects || []).filter(row => row.kind === props.kind)
      .map(row => [row.id, row]));
    filter(search.value, page.value, selected.value?.id);
  } catch (failure) {
    error.value = failure.message;
  } finally { busy.value = false; }
}
function effectSaved(item, result) {
  item.values = result.values;
  item.revision = result.revision;
  const row = selected.value;
  row.revision = result.skill_revisions[row.id];
  for (const [key, value] of Object.entries(result.values)) row.param[key] = Number(value);
}
async function changeLibrary(record) {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  const prompt = record ? `确定删除${label} #${record.id}「${record.name}」及其效果？` :
    `补齐 ${missing.value.length} 种测试兼容技能？将保留已有配招。`;
  if (!confirm(prompt)) return;
  busy.value = admin.definitionBusy.value = true;
  try {
    if (record) await admin.post(api.remove, {id: record.id, kind: props.kind, expected: record.revision});
    else await admin.post(api.presets, {expected: missing.value});
    await load();
    admin.status.value = record ? label + "已删除" : "技能已补齐";
  } catch (failure) { admin.status.value = failure.message; }
  finally { busy.value = admin.definitionBusy.value = false; }
}
onMounted(load);
</script>

<template>
  <div class="layout character-workspace ability-atlas">
    <section class="list-panel" :aria-label="label + '图鉴'">
      <div class="d-flex align-items-center gap-2 mb-3">
        <h2 class="mb-0">{{ label }}图鉴</h2>
        <span class="badge text-bg-secondary">{{ matches.length }}</span>
        <button v-if="!special && missing.length" class="btn btn-sm btn-outline-primary ms-auto"
          :disabled="busy" @click="changeLibrary(null)">补齐 {{ missing.length }} 种缺失技能</button>
      </div>
      <div class="input-group mb-3">
        <input type="search" class="form-control" :aria-label="'查找' + label" :value="search" :disabled="busy"
          placeholder="ID、名称、说明或枚举名" @input="searchFor($event.target.value)">
        <button class="btn btn-outline-secondary" :disabled="busy || !search" @click="searchFor('')">清除</button>
      </div>
      <div v-if="error" class="alert alert-danger" role="alert">{{ error }}
        <button class="btn btn-sm btn-outline-danger" @click="load">重试</button>
      </div>
      <p v-else-if="!rows.length" class="text-body-secondary text-center py-4">{{ busy ? '正在加载…' : '没有匹配记录' }}</p>
      <div v-else ref="list" class="atlas-list">
        <table class="table table-hover align-middle mb-0" :aria-label="label + '列表'">
          <thead><tr><th>ID</th><th>名称</th><th class="text-end">网络值</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.id" :class="{'table-primary': row.id === selected?.id}"
            @click="admin.navigate(() => choose(row))">
            <td class="text-secondary small">{{ row.id }}</td>
            <td>
              <button type="button" :disabled="busy" :aria-pressed="row.id === selected?.id"
                class="atlas-choice d-flex align-items-center gap-2">
                <PreviewImage v-if="special && typeName(row)" compact alt="" loading="lazy"
                  :src="`${characterApi.specialTypes}/${network(row) - 1}/icon?attribute=0`" />
                <span>{{ special ? typeName(row) || row.name : row.name }}
                  <small v-if="typeName(row) && row.name !== typeName(row)" class="d-block text-secondary">
                    {{ special ? row.name : typeName(row) }}
                  </small>
                </span>
              </button>
            </td>
            <td class="text-end small">{{ network(row) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-if="rows.length" class="paging">
        <div class="btn-group btn-group-sm">
          <button class="btn btn-outline-secondary" :disabled="busy || page === 1" @click="go(1)">首页</button>
          <button class="btn btn-outline-secondary" :disabled="busy || page === 1" @click="go(page - 1)">上一页</button>
          <button class="btn btn-outline-secondary" :disabled="busy || page === pages" @click="go(page + 1)">下一页</button>
          <button class="btn btn-outline-secondary" :disabled="busy || page === pages" @click="go(pages)">末页</button>
        </div>
        <span class="small text-secondary">第 {{ page }} / {{ pages }} 页</span>
        <form class="page-jump" aria-label="跳转页码" @submit.prevent="go(jump)">
          <input v-model.number="jump" class="form-control form-control-sm" aria-label="页码" type="number"
            min="1" :max="pages" required :disabled="busy">
          <button class="btn btn-sm btn-outline-primary" :disabled="busy">跳转</button>
        </form>
      </div>
    </section>
    <section ref="detail" :aria-label="label + '详情'">
      <template v-if="selected && !error">
        <div class="d-flex align-items-center gap-3 mb-3">
          <div>
            <h2 class="mb-1">{{ typeName(selected) || selected.name }}</h2>
            <span class="small text-secondary">{{ label }} #{{ selected.id }} · 网络值 {{ network(selected) }}
              <template v-if="symbol(selected)"> · {{ symbol(selected) }}</template>
            </span>
          </div>
          <button class="btn btn-sm btn-outline-danger ms-auto text-nowrap" :disabled="busy"
            @click="changeLibrary(selected)">删除</button>
        </div>
        <p class="form-hint" v-if="!special && data.skill_examples?.[network(selected) - 1]">
          资料例名 {{ data.skill_examples[network(selected) - 1] }}
        </p>
        <SkillRecord :key="selected.id" :record="selected" :disabled="busy" @saved="selected.revision = $event" />
        <SkillEffect v-if="effect" :key="label + effect.id" :effect="effect" :rules="data.special_rules"
          :disabled="busy" @saved="effectSaved" />
        <p v-else class="alert alert-warning">缺少对应效果定义</p>
      </template>
      <p v-else class="text-body-secondary text-center py-5">请选择左侧{{ label }}</p>
    </section>
  </div>
</template>

<style scoped>
.atlas-list { flex: 1; min-height: 8rem; overflow: auto; }
.atlas-list thead { position: sticky; top: 0; z-index: 1; --bs-table-bg: var(--bs-tertiary-bg); }
.atlas-list th { white-space: nowrap; font-size: .875rem; }
.atlas-list tbody tr { cursor: pointer; }
.atlas-choice { background: none; border: none; color: inherit; text-align: left; overflow-wrap: anywhere; width: 100%; padding: 0; }
.atlas-choice :deep(img) { width: 2.25rem; height: 2.25rem; object-fit: contain; }
.page-jump input { width: 5rem; }
@media (max-width: 991px), (max-height: 719px) {
  .atlas-list { max-height: 48vh; }
}
</style>
