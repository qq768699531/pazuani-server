<script setup>
import { api } from "./api.js";
import fc2 from "../../../backend/account/fc2.json";
import { computed, inject, reactive, ref, watch } from "vue";
import { signed, unsigned } from "../context.js";
import PreviewImage from "../shared/PreviewImage.vue";
import { modelImage } from "../shared/resources.js";
import AttributeIcon from "./AttributeIcon.vue";
import { ATTRIBUTES, attributeName } from "./attributes.js";
import CharacterStatistics from "./CharacterStatistics.vue";
import CharacterInitialValues from "./CharacterInitialValues.vue";
import CharacterBasicPanel from "./CharacterBasicPanel.vue";
import CharacterSpecialPanel from "./CharacterSpecialPanel.vue";
import CharacterSources from "./CharacterSources.vue";
import CharacterSkillPanel from "./CharacterSkillPanel.vue";

const props = defineProps({ id: { type: Number, required: true } });
const emit = defineEmits(["saved", "deleted"]);
const admin = inject("admin");
const data = ref(null);
const loading = ref(false), loadError = ref(""), retry = ref(0);
const form = reactive({});
const nameOptions = computed(() => fc2.find(row => row.nameOptions &&
  row.number === Number(form.collection_no) && (row.model == null || row.model === data.value?.model_id))?.nameOptions);
const costume = ref(false);
const preview = part => costume.value && data.value.costume_model_id
  ? modelImage(data.value.costume_model_id, part)
  : `${api.characters}/${data.value.id}/${part}`;

function updateModel(result) {
  const model = Number(result.values.model_id);
  if (model !== data.value.model_id) costume.value = false;
  data.value.model_id = model;
  data.value.costume_model_id = result.costume_model_id;
}
const ready = computed(() => !loading.value && data.value?.id === props.id);
defineExpose({ready, deleteCharacter});
const activeTab = ref("basic");
const tabs = [
  { id: "basic", label: "基础信息" },
  { id: "skills", label: "技能" },
  { id: "special", label: "必杀" },
  { id: "growth", label: "成长数值" },
  { id: "model", label: "模型" },
  { id: "awakening", label: "觉醒" },
  { id: "sources", label: "来源依据" },
];
let base = null;
const skillFields = ["em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"];
const specialFields = ["em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"];
const snapshot = () => Object.fromEntries(Object.entries(form).map(([key, value]) => [key, String(value)]));
const attributeLabel = computed(() => attributeName(form.attribute));

watch([() => props.id, retry], async ([id], _, onCleanup) => {
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  loading.value = true;
  loadError.value = "";
  try {
    const result = await admin.request(`${api.characters}/${id}`, {signal: controller.signal});
    if (controller.signal.aborted) return;
    costume.value = false;
    data.value = result;
    Object.assign(form, {name: result.name, star_id: result.star_id, attribute: result.attribute,
      collection_no: result.collection_no,
      grace_max: result.grace_max ?? "",
      ...Object.fromEntries(skillFields.map((field, index) => [`skill_${index + 1}`, result.skill_ids[field]])),
      ...Object.fromEntries(specialFields.map(field => [field, result.special[field]]))});
    base = snapshot();
  } catch (error) {
    if (controller.signal.aborted) return;
    data.value = null;
    loadError.value = error.message;
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}, { immediate: true });

function stage() {
  if (loading.value || !data.value) return;
  const record = data.value, desired = snapshot(), id = record.id;
  admin.queue.stage(`character:${id}`, base, desired, record.revision, async (previous, next, revision) => {
    const change = {id, expected: revision}, special = {};
    if (next.name !== previous.name) change.name = next.name;
    if (next.star_id !== previous.star_id) change.star_id = unsigned(next.star_id, "星级");
    for (const key of ["attribute", "skill_1", "skill_2", "skill_3", "skill_4"])
      if (next[key] !== previous[key]) change[key] = unsigned(next[key], key);
    if (next.collection_no !== previous.collection_no) change.collection_no = unsigned(next.collection_no, "图鉴 ID");
    if (next.grace_max !== previous.grace_max) change.grace_max = next.grace_max === "" ? null : unsigned(next.grace_max, "加护槽上限");
    for (const key of specialFields)
      if (next[key] !== previous[key]) special[key] = signed(next[key], key);
    if (Object.keys(special).length) change.special = special;
    return (await admin.post(api.characters, {changes: [change]})).revisions[String(id)];
  }, (saved, revision) => {
    base = saved;
    record.revision = revision;
    emit("saved", id, revision);
  });
}
async function deleteCharacter() {
  if (!ready.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    admin.definitionBusy.value = true;
    const source = await admin.request(`${api.characters}/${props.id}`);
    if (!confirm(`确定删除武将 ${source.id}“${source.name}”？此操作无法撤销。`)) return;
    await admin.post(api.characterDelete, {id: source.id, expected: source.copy_revision});
    admin.status.value = "武将定义已删除";
    emit("deleted", source.id);
  } catch (error) { admin.status.value = error.message; }
  finally { admin.definitionBusy.value = false; }
}
</script>

<template>
  <section aria-label="武将详情" :aria-busy="loading">
    <div v-if="loadError" class="alert alert-danger" role="alert">
      加载武将 #{{ id }} 失败：{{ loadError }}
      <button type="button" class="btn btn-sm btn-outline-danger" @click="retry++">重试</button>
    </div>
    <p v-else-if="!data" role="status" class="text-body-secondary text-center py-5">正在加载武将…</p>
    <form v-else :inert="loading" :class="{'opacity-50': loading}" @submit.prevent>
      <fieldset :disabled="loading || admin.definitionBusy.value" class="detail-form">
        <header class="character-detail-header">
          <div id="avatar">
            <PreviewImage :key="data.model_id" :src="preview('avatar')" alt="角色小头像" compact />
          </div>
          <div class="character-identity">
            <h2 class="mb-1">{{ form.name || data.name }}</h2>
            <div class="d-flex flex-wrap align-items-center gap-1 small text-secondary mb-1">
              武将 #{{ data.id }} · 图鉴 {{ form.collection_no ?? '—' }} · 模型 {{ data.model_id }} ·
              <AttributeIcon class="attribute-badge" :attribute="form.attribute" :label="attributeLabel" />
              {{ data.stars.find(star => star.star_id === form.star_id)?.star_level ?? data.star_level }}星
            </div>
          </div>
        </header>

        <nav class="nav nav-tabs detail-tabs" role="tablist" aria-label="武将详情分组">
          <button v-for="tab in tabs" :id="`detail-tab-${tab.id}`" :key="tab.id" class="nav-link"
            :class="{active: activeTab === tab.id}" type="button" role="tab"
            :aria-selected="activeTab === tab.id" :aria-controls="`detail-panel-${tab.id}`"
            @click="activeTab = tab.id">{{ tab.label }}</button>
        </nav>

        <div class="tab-content detail-tab-content">
          <div v-show="activeTab === 'basic'" id="detail-panel-basic" class="tab-pane"
            :class="{active: activeTab === 'basic'}" role="tabpanel" aria-labelledby="detail-tab-basic">
            <div v-if="nameOptions" class="d-flex flex-wrap align-items-center gap-2 mb-2" aria-label="图鉴候选名称">
              <span class="small">采用图鉴名称</span>
              <button v-for="candidate in nameOptions" :key="candidate" type="button"
                class="btn btn-sm btn-outline-primary" :disabled="form.name === candidate"
                @click="form.name = candidate; stage()">{{ candidate }}</button>
            </div>
            <CharacterBasicPanel :form="form" :data="data" :attributes="ATTRIBUTES" @stage="stage" />
          </div>
          <div v-show="activeTab === 'skills'" id="detail-panel-skills" class="tab-pane"
            :class="{active: activeTab === 'skills'}" role="tabpanel" aria-labelledby="detail-tab-skills">
            <CharacterSkillPanel :form="form" :choices="data.skill_choices" @stage="stage" />
          </div>
          <div v-show="activeTab === 'special'" id="detail-panel-special" class="tab-pane"
            :class="{active: activeTab === 'special'}" role="tabpanel" aria-labelledby="detail-tab-special">
            <CharacterSpecialPanel :form="form" :data="data" @stage="stage" />
          </div>
          <div v-show="activeTab === 'growth'" id="detail-panel-growth" class="tab-pane"
            :class="{active: activeTab === 'growth'}" role="tabpanel" aria-labelledby="detail-tab-growth">
            <CharacterStatistics v-if="data.statistics" :id="data.id" :model="data.model_id" :name="form.name" :number="form.collection_no" :values="data.statistics" :revision="data.statistics_revision" />
            <p v-else class="text-body-secondary mb-0">暂无成长数值。</p>
          </div>
          <CharacterInitialValues :id="data.id" :values="data.initial_values" :active-tab="activeTab"
            :revision="data.initial_revision" :awake-model-id="data.awake_model_id" @saved="updateModel">
            <figure class="model-preview">
              <PreviewImage :key="data.model_id" :src="preview('portrait')" alt="角色大立绘" />
              <figcaption v-if="data.costume_model_id">
                <label class="form-check form-switch">
                  <input v-model="costume" type="checkbox" role="switch" class="form-check-input" aria-label="换装预览">
                  换装预览 #{{ data.costume_model_id }}
                </label>
              </figcaption>
            </figure>
          </CharacterInitialValues>
          <div v-show="activeTab === 'sources'" id="detail-panel-sources" class="tab-pane"
            :class="{active: activeTab === 'sources'}" role="tabpanel" aria-labelledby="detail-tab-sources">
            <CharacterSources v-if="activeTab === 'sources'" :number="form.collection_no" :model="data.model_id" :name="form.name" />
          </div>
        </div>
      </fieldset>
    </form>
  </section>
</template>
