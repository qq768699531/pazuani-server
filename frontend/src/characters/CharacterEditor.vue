<script setup>
import { api } from "./api.js";
import { computed, inject, reactive, ref, watch } from "vue";
import { signed, unsigned } from "../context.js";
import PreviewImage from "./PreviewImage.vue";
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
const form = reactive({});
const costume = ref(false);
const previewRoot = computed(() => costume.value && data.value?.costume_model_id
  ? `/admin/api/resources/model/${data.value.costume_model_id}`
  : `${api.characters}/${props.id}`);

function updateModel(result) {
  const model = Number(result.values.model_id);
  if (model !== data.value.model_id) costume.value = false;
  data.value.model_id = model;
  data.value.costume_model_id = result.costume_model_id;
}
const operationBusy = ref(false);
const activeTab = ref("basic");
const tabs = [
  { id: "basic", label: "基础信息" },
  { id: "skills", label: "技能" },
  { id: "special", label: "必杀" },
  { id: "growth", label: "成长数值" },
  { id: "awakening", label: "模型与觉醒" },
  { id: "sources", label: "来源依据" },
];
let base = null;
const attributes = ATTRIBUTES;
const skillFields = ["em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"];
const specialFields = ["em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"];
const snapshot = () => Object.fromEntries(Object.entries(form).map(([key, value]) => [key, String(value)]));
const attributeLabel = computed(() => attributeName(form.attribute));

watch(() => props.id, async id => {
  try {
    const result = await admin.request(`${api.characters}/${id}`);
    if (props.id !== id) return;
    costume.value = false;
    data.value = result;
    Object.assign(form, {name: result.name, star_id: result.star_id, attribute: result.attribute,
      collection_no: result.collection_no,
      grace_max: result.grace_max ?? "",
      ...Object.fromEntries(skillFields.map((field, index) => [`skill_${index + 1}`, result.skill_ids[field]])),
      ...Object.fromEntries(specialFields.map(field => [field, result.special[field]]))});
    base = snapshot();
  } catch (error) { data.value = null; admin.status.value = error.message; }
}, { immediate: true });

function stage() {
  if (!data.value) return;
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
  if (operationBusy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    operationBusy.value = true;
    admin.definitionBusy.value = true;
    const source = await admin.request(`${api.characters}/${props.id}`);
    if (!confirm(`确定删除武将 ${source.id}“${source.name}”？此操作无法撤销。`)) return;
    await admin.post(api.characterDelete, {id: source.id, expected: source.copy_revision});
    admin.status.value = "武将定义已删除";
    emit("deleted", source.id);
  } catch (error) { admin.status.value = error.message; }
  finally { operationBusy.value = false; admin.definitionBusy.value = false; }
}
</script>

<template>
  <section aria-label="武将详情">
    <form v-if="data" @submit.prevent>
      <fieldset :disabled="operationBusy" class="detail-form">
        <header class="character-detail-header">
          <div class="previews character-previews">
            <figure><PreviewImage :key="data.model_id" :src="`${previewRoot}/portrait`" alt="角色大立绘" /><figcaption>大立绘</figcaption></figure>
            <figure id="avatar"><PreviewImage :key="data.model_id" :src="`${previewRoot}/avatar`" alt="角色小头像" /><figcaption>小头像</figcaption></figure>
            <figure id="special-icon">
              <PreviewImage :src="Number(form.em_geo) >= 1 && Number(form.em_geo) <= 20 ? `${api.specialTypes}/${Number(form.em_geo) - 1}/icon?attribute=${form.attribute}` : ''" alt="当前必杀图标" />
              <figcaption>必杀图标</figcaption>
            </figure>
          </div>
          <div class="character-identity">
            <h2 class="mb-1">{{ form.name || data.name }}</h2>
            <div class="d-flex flex-wrap align-items-center gap-1 small text-secondary mb-1">
              武将 #{{ data.id }} · 图鉴 {{ form.collection_no ?? '—' }} · 模型 {{ data.model_id }} ·
              <AttributeIcon class="attribute-badge" :attribute="form.attribute" :label="attributeLabel" />
              {{ data.stars.find(star => star.star_id === form.star_id)?.star_level ?? data.star_level }}星
            </div>
            <label v-if="data.costume_model_id" class="form-check form-switch mb-1">
              <input v-model="costume" type="checkbox" role="switch" class="form-check-input" aria-label="换装预览">
              <span class="form-check-label">换装预览</span>
              <span class="small text-secondary ms-2">{{ costume ? '换装' : '普通' }} #{{ costume ? data.costume_model_id : data.model_id }}</span>
            </label>
            <p class="small text-body-secondary mb-0">{{ data.special_rules?.[form.em_geo - 1]?.name || data.special.em_spatname }}</p>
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
            <CharacterBasicPanel :form="form" :data="data" :attributes="attributes" @stage="stage" />
            <div class="border-top mt-3 pt-3 text-end">
              <button class="btn btn-outline-danger btn-sm" type="button" @click="deleteCharacter">删除武将</button>
            </div>
          </div>
          <div v-show="activeTab === 'skills'" id="detail-panel-skills" class="tab-pane"
            :class="{active: activeTab === 'skills'}" role="tabpanel" aria-labelledby="detail-tab-skills">
            <CharacterSkillPanel :form="form" :data="data" @stage="stage" />
          </div>
          <div v-show="activeTab === 'special'" id="detail-panel-special" class="tab-pane"
            :class="{active: activeTab === 'special'}" role="tabpanel" aria-labelledby="detail-tab-special">
            <CharacterSpecialPanel :form="form" :data="data" @stage="stage" />
          </div>
          <div v-show="activeTab === 'growth'" id="detail-panel-growth" class="tab-pane"
            :class="{active: activeTab === 'growth'}" role="tabpanel" aria-labelledby="detail-tab-growth">
            <CharacterStatistics v-if="data.statistics" :id="id" :values="data.statistics" :revision="data.statistics_revision" />
            <p v-else class="text-body-secondary mb-0">暂无成长数值。</p>
          </div>
          <div v-show="activeTab === 'awakening'" id="detail-panel-awakening" class="tab-pane"
            :class="{active: activeTab === 'awakening'}" role="tabpanel" aria-labelledby="detail-tab-awakening">
            <CharacterInitialValues v-if="data.initial_values" :id="id" :values="data.initial_values"
              :revision="data.initial_revision" :awake-model-id="data.awake_model_id"
              @saved="updateModel" />
            <p v-else class="text-body-secondary mb-0">暂无模型与觉醒初始值。</p>
          </div>
          <div v-show="activeTab === 'sources'" id="detail-panel-sources" class="tab-pane"
            :class="{active: activeTab === 'sources'}" role="tabpanel" aria-labelledby="detail-tab-sources">
            <CharacterSources v-if="activeTab === 'sources'" :number="form.collection_no" :model="data.model_id" :name="form.name" />
          </div>
        </div>
      </fieldset>
    </form>
  </section>
</template>
