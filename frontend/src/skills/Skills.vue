<script setup>
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import { computed, inject, onActivated, onDeactivated, onMounted, ref } from "vue";
import { libraries } from "./api.js";
import { api as characterApi } from "../characters/api.js";
import PreviewImage from "../characters/PreviewImage.vue";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";

const props = defineProps({
  kind: {type: String, default: "skill"},
  effectsOnly: Boolean,
  focus: Number,
});
const emit = defineEmits(["open"]);
const special = props.kind === "special";
const label = special ? "必杀" : props.effectsOnly ? "技能效果" : "技能";
const textOnly = !special && !props.effectsOnly;
const api = libraries[props.kind];
const admin = inject("admin");
const data = ref({}), records = ref([]), effects = ref([]);
const bySkill = computed(() => {
  const result = new Map();
  for (const item of effects.value)
    for (const id of item.references || []) result.set(id, item);
  return result;
});
const byId = computed(() => new Map(records.value.map(row => [row.id, row])));
const entries = computed(() => props.effectsOnly ? effects.value : records.value);
function linkedSkills(item) {
  return (item.references || []).map(id => byId.value.get(id)).filter(Boolean);
}
function title(row) {
  if (!props.effectsOnly) return row.name || "未配置";
  return linkedSkills(row).map(skill => skill.name || "未配置").join("、") || "未关联技能";
}
const busy = ref(false), error = ref("");
const search = ref(""), matches = ref([]), selected = ref(null);
const list = ref(null), detail = ref(null);
const pageSize = 10, page = ref(1);
const pages = computed(() => Math.max(1, Math.ceil(matches.value.length / pageSize)));
const rows = computed(() => matches.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const effect = computed(() => props.effectsOnly ? selected.value : bySkill.value.get(selected.value?.id));
const missing = computed(() => data.value.missing_skills || []);

function network(row) {
  if (props.effectsOnly) return Number(row.values.em_cnattypeid);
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
  page.value = Math.min(pages.value, Math.max(1, number));
  choose(rows.value.find(row => row.id === preferred) || rows.value[0] || null);
  if (list.value) list.value.scrollTop = 0;
}
function matching(value) {
  const term = value.trim().toLowerCase();
  return entries.value.filter(row => !term ||
    [row.id, title(row), row.description, ...(special || props.effectsOnly ? [typeName(row), symbol(row)] : []),
      ...(props.effectsOnly ? linkedSkills(row).flatMap(skill => [skill.id, skill.description]) : [])]
      .join(" ").toLowerCase().includes(term));
}
function filter(value, number = 1, preferred) {
  matches.value = matching(value);
  showPage(number, preferred);
}
function searchFor(value) {
  search.value = value;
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
    effects.value = (result.effects || []).filter(row => row.kind === props.kind &&
      (!row.references?.length || linkedSkills(row).length));
    if (focus == null) {
      filter(search.value, page.value, selected.value?.id);
    } else {
      let index = matching(search.value).findIndex(row => row.id === focus);
      if (index < 0 && search.value) {
        search.value = "";
        index = entries.value.findIndex(row => row.id === focus);
      }
      filter(search.value, Math.floor(index / pageSize) + 1, focus);
      if (index < 0) {
        choose(null);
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
  for (const row of linkedSkills(item)) {
    row.revision = result.skill_revisions[row.id];
    for (const [key, value] of Object.entries(result.values)) row.param[key] = Number(value);
  }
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
  <AtlasLayout class="ability-atlas" :label="label + '图鉴'" :page="page" :busy="busy" :selection="selected?.id">
    <template #list>
      <AtlasHeader :title="label + '图鉴'" :unit="label" :total="matches.length">
        <button v-if="!special && !effectsOnly && missing.length" class="btn btn-sm btn-outline-primary ms-auto"
          :disabled="busy" @click="changeLibrary(null)">补齐 {{ missing.length }} 种缺失技能</button>
      </AtlasHeader>
      <div class="input-group mb-3">
        <input type="search" class="form-control" :aria-label="'查找' + label" :value="search" :disabled="busy"
          :placeholder="textOnly ? 'ID、技能名称或说明' : 'ID、名称、说明或枚举名'" @input="searchFor($event.target.value)">
        <button class="btn btn-outline-secondary" :disabled="busy || !search" @click="searchFor('')">清除</button>
      </div>
      <div v-if="error" class="alert alert-danger" role="alert">{{ error }}
        <button class="btn btn-sm btn-outline-danger" @click="load(focus)">重试</button>
      </div>
      <p v-else-if="!rows.length" class="text-body-secondary text-center py-4">{{ busy ? '正在加载…' : '没有匹配记录' }}</p>
      <div v-else ref="list" class="atlas-list">
        <table class="table table-hover align-middle mb-0" :aria-label="label + '列表'">
          <thead><tr><th>ID</th><th>{{ effectsOnly ? '关联技能' : '名称' }}</th><th class="text-end">{{ textOnly ? '效果 ID' : '网络值' }}</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.id" :class="{'table-primary': row.id === selected?.id}"
            @click="admin.navigate(() => choose(row))">
            <td class="text-secondary small">{{ row.id }}</td>
            <td>
              <button type="button" :disabled="busy" :aria-pressed="row.id === selected?.id"
                class="atlas-choice d-flex align-items-center gap-2">
                <PreviewImage v-if="special && typeName(row)" compact alt="" loading="lazy"
                  :src="`${characterApi.specialTypes}/${network(row) - 1}/icon?attribute=0`" />
                <span>{{ special ? typeName(row) || row.name : title(row) }}
                  <small v-if="!textOnly && typeName(row) && title(row) !== typeName(row)" class="d-block text-secondary">
                    {{ special ? row.name : typeName(row) }}
                  </small>
                </span>
              </button>
            </td>
            <td class="text-end small">{{ textOnly ? bySkill.get(row.id)?.id ?? '—' : network(row) }}</td>
          </tr></tbody>
        </table>
      </div>
      <Pagination v-if="rows.length" :prefix="effectsOnly ? 'skill-effect' : kind" :label="label" :page="page" :pages="pages"
        :busy="busy" :load="showPage" />
    </template>
    <section ref="detail" :aria-label="label + '详情'">
      <template v-if="selected && !error">
        <div class="d-flex align-items-center gap-3 mb-3">
          <div>
            <h2 class="mb-1">{{ special || effectsOnly ? typeName(selected) || title(selected) : title(selected) }}</h2>
            <span class="small text-secondary">{{ label }} #{{ selected.id }}
              <template v-if="!textOnly"> · 网络值 {{ network(selected) }}
                <template v-if="symbol(selected)"> · {{ symbol(selected) }}</template>
              </template>
            </span>
          </div>
          <button v-if="!effectsOnly" class="btn btn-sm btn-outline-danger ms-auto text-nowrap" :disabled="busy"
            @click="changeLibrary(selected)">删除</button>
        </div>
        <SkillRecord v-if="!effectsOnly" :key="selected.id" :record="selected" :disabled="busy"
          @saved="selected.revision = $event" />
        <div v-else class="mb-3">
          关联技能
          <button v-for="skill in linkedSkills(selected)" :key="skill.id" type="button"
            class="btn btn-sm btn-outline-primary ms-2" :disabled="busy" @click="emit('open', 'skills', skill.id)">
            #{{ skill.id }} · {{ skill.name || "未配置" }}
          </button>
          <span v-if="!linkedSkills(selected).length" class="text-secondary">无</span>
        </div>
        <p v-if="!effect" class="alert alert-warning">缺少对应效果定义</p>
        <SkillEffect v-else-if="special || effectsOnly" :key="label + effect.id" :effect="effect"
          :rules="data.special_rules" :disabled="busy" @saved="effectSaved" />
        <button v-else type="button" class="btn btn-outline-primary mt-3" :disabled="busy"
          @click="emit('open', 'skillEffects', effect.id)">
          编辑技能效果 #{{ effect.id }}
        </button>
      </template>
      <p v-else class="text-body-secondary text-center py-5">请选择左侧{{ label }}</p>
    </section>
  </AtlasLayout>
</template>
