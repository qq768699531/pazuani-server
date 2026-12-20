<script setup>
import AtlasOptions from "../shared/AtlasOptions.vue";
import { arrange } from "../shared/atlasOptions.js";
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasSearch from "../shared/AtlasSearch.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import { computed, inject, onActivated, onDeactivated, onMounted, ref } from "vue";
import { libraries } from "./api.js";
import { specialIcon } from "../shared/resources.js";
import PreviewImage from "../shared/PreviewImage.vue";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";
import { skillSource } from "./skillSource.js";

const props = defineProps({
  kind: {type: String, default: "skill"},
  effectsOnly: Boolean,
  focus: Number,
});
const emit = defineEmits(["open"]);
const special = props.kind === "special";
const label = special ? "必杀" : props.effectsOnly ? "技能效果" : "技能";
const concrete = !special && !props.effectsOnly;
const api = libraries[props.kind];
const admin = inject("admin");
const data = ref({}), records = ref([]), effects = ref([]);
const bySkill = computed(() => {
  const result = new Map();
  for (const item of effects.value)
    for (const id of item.references || []) result.set(id, item);
  return result;
});
const types = computed(() => data.value.skill_types || []);
const entries = computed(() => props.effectsOnly ? types.value : records.value);
const grouped = computed(() => {
  const groups = new Map();
  for (const skill of records.value) {
    const index = skill.param.em_cnattypeid - 1;
    if (!groups.has(index)) groups.set(index, []);
    groups.get(index).push(skill);
  }
  for (const skills of groups.values())
    skills.sort((a, b) => a.name.localeCompare(b.name, "ja", {numeric: true}));
  return groups;
});
function linkedSkills(type) {
  return grouped.value.get(type.id) || [];
}
function title(row) {
  return row.name || "未配置";
}
const busy = ref(false), error = ref("");
const search = ref(""), matches = ref([]), selected = ref(null);
const pageSize = ref(10), page = ref(1);
const pages = computed(() => Math.max(1, Math.ceil(matches.value.length / pageSize.value)));
const rows = computed(() => matches.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value));
const effect = computed(() => bySkill.value.get(selected.value?.id));
const source = computed(() => concrete && selected.value?.name && skillSource(selected.value.name));
const missing = computed(() => data.value.missing_skills || []);

function network(row) {
  if (props.effectsOnly) return row.id + 1;
  return special ? row.param.em_geo : row.param.em_cnattypeid;
}
function typeName(row) {
  const index = network(row) - 1;
  return special ? data.value.special_rules?.[index]?.name : types.value.find(type => type.id === index)?.name;
}
function symbol(row) {
  const index = network(row) - 1;
  return special ? data.value.special_rules?.[index]?.symbol : data.value.client_symbols?.PuzzleSkillType?.[index];
}
function resizePage(size, target) {
  pageSize.value = size;
  page.value = target;
}
function showPage(number, preferred) {
  page.value = Math.min(pages.value, Math.max(1, number));
  selected.value = rows.value.find(row => row.id === preferred) || rows.value[0] || null;
}
const options = ref({});
const fields = computed(() => {
  const result = {id: {label: "ID"}, name: {label: "名称", get: row => (special && typeName(row)) || title(row)}};
  if (props.effectsOnly) {
    result.count = {label: "技能数", get: row => linkedSkills(row).length, number: true};
  } else {
    const get = row => special ? network(row) : network(row) - 1;
    const choices = Object.fromEntries(entries.value.map(row =>
      [get(row), [get(row), typeName(row)].filter(v => v != null).join(" · ")]));
    result.type = {label: special ? "网络值" : "类型 ID", get, choices};
  }
  return result;
});
function applyOptions(next) {
  admin.navigate(() => {
    options.value = next;
    filter(search.value);
  });
}
function matching(value) {
  const term = value.trim().toLowerCase();
  const found = entries.value.filter(row => !term ||
    [row.id, title(row), row.description, ...(special || props.effectsOnly ? [typeName(row), symbol(row)] : []),
      ...(props.effectsOnly ? linkedSkills(row).flatMap(skill => [skill.id, skill.description]) : [])]
      .join(" ").toLowerCase().includes(term));
  return arrange(found, fields.value, options.value);
}
function filter(value, number = 1, preferred) {
  matches.value = matching(value);
  showPage(number, preferred);
}
function searchFor(value) {
  admin.navigate(() => filter(value));
}
let generation = 0;
async function load(focus) {
  const request = ++generation;
  busy.value = true;
  error.value = "";
  try {
    const result = await admin.request(api.records);
    if (request !== generation) return;
    data.value = result;
    // An empty type-0 record represents an unused awakening slot.
    records.value = result.records.filter(row => row.kind === props.kind &&
      (special || row.name || row.description || row.param.em_cnattypeid !== 0));
    effects.value = (result.effects || []).filter(row => row.kind === props.kind);
    if (focus == null) {
      filter(search.value, page.value, selected.value?.id);
    } else {
      let index = matching(search.value).findIndex(row => row.id === focus);
      if (index < 0 && (search.value || Object.keys(options.value).length)) {
        search.value = "";
        options.value = {};
        index = entries.value.findIndex(row => row.id === focus);
      }
      filter(search.value, Math.floor(index / pageSize.value) + 1, focus);
      if (index < 0) {
        selected.value = null;
        admin.status.value = label + " #" + focus + " 已不存在";
      }
    }
  } catch (failure) {
    if (request === generation) error.value = failure.message;
  } finally { if (request === generation) busy.value = false; }
}
function effectSaved(item, result) {
  item.values = result.values;
  item.revision = result.revision;
  for (const row of records.value.filter(skill => item.references.includes(skill.id))) {
    row.revision = result.skill_revisions[row.id];
    for (const [key, value] of Object.entries(result.values)) row.param[key] = Number(value);
  }
}
async function addLevel() {
  if (busy.value || admin.definitionBusy.value) return;
  const source = selected.value;
  const level = prompt("输入新等级。新技能沿用当前说明与参数，请按该等级单独校准。");
  if (level === null) return;
  if (!/^[1-9][0-9]*$/.test(level) || Number(level) >= 2 ** 31) {
    admin.status.value = "请输入有效的正整数等级";
    return;
  }
  busy.value = admin.definitionBusy.value = true;
  try {
    const result = await admin.post(api.level, {source_id: source.id, level: Number(level), expected: source.revision});
    await load(result.id);
    admin.status.value = "新等级已创建，请核对本级说明和参数";
  } catch (failure) { admin.status.value = failure.message; }
  finally { busy.value = admin.definitionBusy.value = false; }
}
async function changeLibrary(record) {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  const prompt = record ? `确定删除${label} #${record.id}「${record.name}」及其独立参数？` :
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
// The two cached views keep separate filters but must pick up each other's saves.
let inactive = false;
onMounted(() => load(props.focus));
onDeactivated(() => { inactive = true; generation++; });
onActivated(() => {
  if (inactive) load(props.focus);
  inactive = false;
});
</script>

<template>
  <AtlasLayout class="ability-atlas" :class="{'two-lines': special || effectsOnly}"
    :page-size="pageSize" @resize-page="resizePage" :label="label + '图鉴'" :page="page" :busy="busy" :selection="selected?.id">
    <template #list>
      <AtlasHeader :title="label + '图鉴'" :unit="label" :total="matches.length">
        <button class="btn btn-sm btn-primary" :disabled="busy || !admin.canSave.value" @click="admin.queue.tick()">保存</button>
        <button v-if="concrete" class="btn btn-sm btn-outline-primary"
          :disabled="busy || !!error || !selected || !typeName(selected)" @click="admin.navigate(addLevel)">新增等级</button>
        <button v-if="!effectsOnly" class="btn btn-sm btn-outline-danger" :disabled="busy || !!error || !selected"
          @click="changeLibrary(selected)">删除{{ label }}</button>
        <button v-if="concrete && missing.length" class="btn btn-sm btn-outline-primary"
          :disabled="busy" @click="changeLibrary(null)">补齐 {{ missing.length }} 种缺失技能</button>
      </AtlasHeader>
      <AtlasSearch v-model="search" live :label="'查找' + label" :busy="busy" @search="searchFor"
        :placeholder="concrete ? 'ID、技能名称或说明' : 'ID、名称、说明或枚举名'" />
      <AtlasOptions :fields="fields" :options="options" :busy="busy" @apply="applyOptions" />
      <div v-if="error" class="alert alert-danger" role="alert">{{ error }}
        <button class="btn btn-sm btn-outline-danger" @click="load(focus)">重试</button>
      </div>
      <p v-else-if="!rows.length" class="text-body-secondary text-center py-4">{{ busy ? '正在加载…' : '没有匹配记录' }}</p>
      <div v-else class="atlas-list">
        <table class="table table-hover align-middle mb-0" :aria-label="label + '列表'">
          <thead><tr><th>ID</th><th>{{ effectsOnly ? '效果类型' : '名称' }}</th>
            <th class="text-end">{{ effectsOnly ? '技能数' : concrete ? '类型 ID' : '网络值' }}</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.id" :class="{'table-primary': row.id === selected?.id}"
            @click="admin.navigate(() => selected = row)">
            <td class="text-secondary small">{{ row.id }}</td>
            <td>
              <button type="button" :disabled="busy" :aria-pressed="row.id === selected?.id"
                class="atlas-choice d-flex align-items-center gap-2">
                <PreviewImage v-if="special && typeName(row)" compact alt="" loading="lazy"
                  :src="specialIcon(network(row) - 1)" />
                <span :title="[typeName(row), title(row), effectsOnly && symbol(row)].filter(Boolean).join(' · ')">{{ special ? typeName(row) || row.name : title(row) }}
                  <small v-if="effectsOnly" class="d-block text-secondary text-break">{{ symbol(row) }}</small>
                  <small v-if="special && typeName(row) && title(row) !== typeName(row)" class="d-block text-secondary">
                    {{ row.name }}
                  </small>
                </span>
              </button>
            </td>
            <td class="text-end small">
              <template v-if="effectsOnly">{{ linkedSkills(row).length }}</template>
              <template v-else-if="special">{{ network(row) }}</template>
              <template v-else>{{ typeName(row) ? network(row) - 1 : '—' }}</template>
            </td>
          </tr></tbody>
        </table>
      </div>
      <Pagination v-if="rows.length" :prefix="effectsOnly ? 'skill-effect' : kind" :label="label" :page="page" :pages="pages"
        :busy="busy" :load="showPage" />
    </template>
    <section :aria-label="label + '详情'">
      <template v-if="selected && !error">
        <header class="mb-3">
          <h2 class="mb-1">{{ special ? typeName(selected) || title(selected) : title(selected) }}</h2>
          <span class="small text-secondary">{{ label }} #{{ selected.id }}
            <template v-if="!concrete"> · 网络值 {{ network(selected) }}
              <template v-if="symbol(selected)"> · {{ symbol(selected) }}</template>
            </template>
          </span>
        </header>
        <SkillRecord :record="selected" :disabled="busy" @saved="selected.revision = $event" />
        <p v-if="source" class="small mt-2 mb-0">
          <span v-if="source.note" class="text-warning-emphasis me-2">{{ source.note }}</span>
          <a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }} ↗</a>
        </p>
        <div v-if="effectsOnly" class="mt-3">
          <p class="form-hint">类型名称和说明只用于后台。枚举和网络值由客户端固定。</p>
          <h3 class="h6">关联技能（{{ linkedSkills(selected).length }}）</h3>
          <div class="d-flex flex-wrap gap-2">
            <button v-for="skill in linkedSkills(selected)" :key="skill.id" type="button"
              class="btn btn-sm btn-outline-primary" :disabled="busy" @click="emit('open', 'skills', skill.id)">
              #{{ skill.id }} · {{ title(skill) }}
            </button>
            <span v-if="!linkedSkills(selected).length" class="text-secondary">暂无关联技能</span>
          </div>
        </div>
        <template v-else>
          <button v-if="concrete && typeName(selected)" type="button" class="btn btn-outline-secondary my-2" :disabled="busy"
            @click="admin.navigate(() => emit('open', 'skillEffects', network(selected) - 1))">
            查看效果类型 #{{ network(selected) - 1 }} · {{ typeName(selected) }}
          </button>
          <SkillEffect v-if="effect" :effect="effect" :types="types"
            :rules="data.special_rules" :disabled="busy" @saved="effectSaved" />
          <p v-else class="alert alert-warning">缺少对应效果定义</p>
        </template>
      </template>
      <p v-else class="text-body-secondary text-center py-5">请选择左侧{{ label }}</p>
    </section>
  </AtlasLayout>
</template>
