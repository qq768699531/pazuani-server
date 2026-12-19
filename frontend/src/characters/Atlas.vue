<script setup>
import AtlasLayout from "../shared/AtlasLayout.vue";
import { computed, inject, onMounted, ref } from "vue";
import { useDraftPrompt } from "../shared/useDraftPrompt.js";
import AtlasSearch from "../shared/AtlasSearch.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import PreviewImage from "../shared/PreviewImage.vue";
import ModelDetails from "./ModelDetails.vue";
import { modelImage } from "../shared/resources.js";

const props = defineProps({kind: {type: String, required: true}, focus: Number});
const emit = defineEmits(["open"]);
const admin = inject("admin");
const monsters = props.kind === "monsters";
const endpoint = "/admin/api/atlas";
const search = ref(""), applied = ref(""), filter = ref("all"), page = ref(1);
const result = ref({items: [], total: 0, page_size: 12}), busy = ref(false), error = ref("");
const model = ref(null), draft = ref(null), original = ref(null), editing = ref(false);
const pages = computed(() => Math.max(1, Math.ceil(result.value.total / result.value.page_size)));
const dirty = computed(() => JSON.stringify(draft.value) !== original.value && !!draft.value);
const prompt = "放弃未保存的妖魔配置？";
const labels = {all: "全部模型", pending: "待分类", portrait: "仅立绘", complete: "立绘和头像",
  linked: "已关联", archived: "仅资源记录"};
const numbers = [
  ["hp", "生命", 1], ["attack", "攻击", 0], ["defense", "防御", 0], ["money", "胜利金币", 0],
];
useDraftPrompt(dirty, prompt);

function select(row) {
  if (!monsters) { model.value = row; return; }
  if (!row) { draft.value = original.value = null; return; }
  const {available, ...item} = row;
  editing.value = true;
  draft.value = item;
  original.value = JSON.stringify(item);
}
function create() {
  editing.value = false;
  draft.value = {id: "", name: "", model_id: "", battle_model_id: "",
    template_id: "", attribute: 0, hp: 500, attack: 10, defense: 0, money: 100, enabled: false};
  original.value = JSON.stringify(draft.value);
}
const requestedSize = ref(null);
function resizePage(size, target) {
  requestedSize.value = size;
  return load(target, applied.value, filter.value, null, true);
}
async function load(target = 1, term = applied.value, mode = filter.value, focus = null, resizing = false) {
  busy.value = true;
  error.value = "";
  try {
    const query = new URLSearchParams({kind: props.kind, search: term, filter: mode, page: target});
    if (requestedSize.value) query.set("page_size", requestedSize.value);
    if (focus != null && !term && monsters) query.set("focus", focus);
    const data = await admin.request(`${endpoint}?${query}`);
    if (target > 1 && !data.items.length) return await load(1, term, mode, focus, resizing);
    // A resize must not rebase an open draft onto a newer server revision.
    if (resizing && monsters && draft.value) data.revision = result.value.revision;
    result.value = data;
    filter.value = mode;
    page.value = data.page ?? target;
    applied.value = term;
    if (!resizing) select(data.items.find(row => row.id === focus) || data.items[0] || null);
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
function navigate(action) { if (!busy.value) admin.navigate(action); }
async function saveMonster(remove = false) {
  if (!draft.value || busy.value || admin.definitionBusy.value) return;
  const operation = remove ? "delete" : editing.value ? "update" : "create";
  const item = remove ? {id: draft.value.id} : draft.value;
  if (remove && !confirm(`删除妖魔 #${item.id}“${draft.value.name}”？进行中的讨伐仍保留原配置。`)) return;
  admin.definitionBusy.value = busy.value = true;
  error.value = "";
  try {
    const saved = await admin.post(endpoint, {operation, item, expected: result.value.revision});
    result.value.revision = saved.revision;
    original.value = JSON.stringify(draft.value);
    admin.status.value = "已保存";
    search.value = "";
    await load(remove ? page.value : 1, "", "all", remove ? null : item.id);
  } catch (reason) { error.value = reason.message; }
  finally { admin.definitionBusy.value = busy.value = false; }
}
onMounted(() => load(1, "", "all", props.focus));
</script>

<template>
  <AtlasLayout :page-size="result.page_size" @resize-page="resizePage" :label="monsters ? '妖魔图鉴' : '模型资源库'" :page="page" :busy="busy" :selection="draft?.id ?? model?.id">
    <template #list>
      <AtlasHeader :title="monsters ? '妖魔图鉴' : '模型资源库'" :unit="monsters ? '妖魔' : '模型'"
        :total="result.total">
        <template #default v-if="monsters">
          <button class="btn btn-sm btn-primary" type="submit" form="monster-form" :disabled="busy || !dirty">保存</button>
          <button class="btn btn-sm btn-outline-primary" :disabled="busy || !result.revision" @click="navigate(create)">新增妖魔</button>
          <button class="btn btn-sm btn-outline-danger" :disabled="busy || !editing || !draft"
            @click="saveMonster(true)">删除妖魔</button>
        </template>
      </AtlasHeader>
      <AtlasSearch v-model="search" label="名称或编号" placeholder="名称或编号" :busy="busy" :applied="applied"
        @search="term => navigate(() => load(1, term.trim()))" />
      <select v-if="!monsters" class="form-select mb-2" aria-label="筛选模型" :value="filter" :disabled="busy"
        @change="load(1, applied, $event.target.value)">
        <option v-for="(label, key) in labels" :key="key" :value="key">{{ label }}</option>
      </select>
      <div class="atlas-list" :key="page">
        <button v-for="row in result.items" :key="row.id" type="button" :disabled="busy"
          class="atlas-entry" :aria-pressed="monsters ? editing && draft?.id === row.id : model?.id === row.id"
          @click="navigate(() => select(row))">
          <PreviewImage v-if="monsters || row.images.length"
            :src="monsters ? modelImage(row.model_id) : modelImage(row.id, row.images.includes('avatar') ? 'avatar' : 'portrait')"
            alt="" compact />
          <span :title="row.name || row.links?.[0]?.name || row.characters?.[0]?.name">#{{ row.id }} {{ row.name || row.links?.[0]?.name || row.characters?.[0]?.name || '' }}</span>
          <small v-if="monsters" :class="row.enabled && row.available ? 'text-success' : 'text-secondary'">
            {{ !row.available ? '资源不可用' : row.enabled ? '已启用' : '停用' }}
          </small>
          <small v-else>{{ row.pending ? '待分类' : '已关联' }} · {{ row.images.length === 2 ? '完整' :
            row.images.includes('portrait') ? '仅立绘' : row.images.length ? '仅头像' : '无资源' }}</small>
        </button>
        <p v-if="!busy && !result.items.length" class="text-secondary text-center my-4">
          {{ applied ? "没有匹配记录" : monsters ? "暂无妖魔定义" : "没有符合条件的模型" }}
        </p>
      </div>
      <Pagination v-if="result.total" :key="applied + ':' + filter" :prefix="kind" :label="monsters ? '妖魔' : '模型'"
        :page="page" :pages="pages" :busy="busy" :load="number => load(number)" />
    </template>
    <section :aria-label="monsters ? '妖魔详情' : '模型详情'">
      <p v-if="error" class="alert alert-danger" role="alert">{{ error }}</p>
      <ModelDetails v-if="model" :model="model" :busy="busy" @open="(kind, id) => emit('open', kind, id)" />
      <form v-else-if="draft" id="monster-form" @submit.prevent="saveMonster()">
        <fieldset class="detail-form" :disabled="busy">
          <div class="d-flex align-items-center gap-2 mb-3">
            <h2 class="mb-0">{{ editing ? draft.name : "新增妖魔" }}</h2>
            <label class="ms-auto"><input type="checkbox" v-model="draft.enabled"> 启用讨伐</label>
          </div>
          <div class="row g-2">
            <label class="col-4">妖魔 ID<input v-model="draft.id" type="number" min="1" required :disabled="editing"></label>
            <label class="col-8">名称<input v-model.trim="draft.name" maxlength="100" required></label>
          </div>
          <div class="row g-2">
            <label v-for="key in ['model_id','battle_model_id']" :key="key" class="col-6">
              {{ key === 'model_id' ? '展示模型' : '战斗模型' }}
              <input v-model="draft[key]" type="number" min="1" required>
              <span class="monster-preview">
                <PreviewImage v-if="draft[key] > 0" :src="modelImage(draft[key])" alt="模型立绘" />
                <span v-else>输入模型编号</span>
              </span>
            </label>
          </div>
          <div class="row g-2">
            <label class="col-6">技能来源定义 ID<input v-model="draft.template_id" type="number" min="1" required></label>
            <label class="col-6">属性<select v-model="draft.attribute">
              <option v-for="(name, index) in ['炎','冰','岚','圣','魔']" :key="index" :value="index">{{ name }}</option>
            </select></label>
            <label v-for="[key, label, min] in numbers" :key="key" class="col-6 col-xl-3">{{ label }}
              <input v-model="draft[key]" type="number" :min="min" max="2147483647" required>
            </label>
          </div>
        </fieldset>
      </form>
      <p v-else-if="!busy && !error" class="text-secondary">
        {{ monsters ? "点击“新增妖魔”创建妖魔定义。" : "请选择模型" }}
      </p>
    </section>
  </AtlasLayout>
</template>
