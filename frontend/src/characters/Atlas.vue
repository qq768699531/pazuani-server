<script setup>
import AtlasOptions from "../shared/AtlasOptions.vue";
import AtlasLayout from "../shared/AtlasLayout.vue";
import { computed, inject, onMounted, ref } from "vue";
import AtlasSearch from "../shared/AtlasSearch.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import PreviewImage from "../shared/PreviewImage.vue";
import ModelDetails from "./ModelDetails.vue";
import { modelImage } from "../shared/resources.js";

const props = defineProps({focus: Number});
const emit = defineEmits(["open"]);
const admin = inject("admin");
const endpoint = "/admin/api/atlas";
const search = ref(""), applied = ref(""), page = ref(1);
const result = ref({items: [], total: 0, page_size: 12}), busy = ref(false), error = ref("");
const model = ref(null);
const pages = computed(() => Math.max(1, Math.ceil(result.value.total / result.value.page_size)));
const labels = {pending: "未关联", portrait: "仅立绘", complete: "立绘和头像",
  generated: "补制头像", linked: "已关联"};

const options = ref({});
const fields = {id: {label: "模型 ID", short: "ID"}, name: {label: "名称"},
  filter: {label: "状态", choices: labels, sortable: false}, images: {label: "资源数",
  choices: ["无资源", "1 项", "2 项"]}, links: {label: "关联数"}};
const requestedSize = ref(null);
function resizePage(size, target) {
  requestedSize.value = size;
  return load(target, applied.value, model.value?.id);
}
async function load(target = 1, term = applied.value, focus = null, next = options.value) {
  busy.value = true;
  error.value = "";
  try {
    const query = new URLSearchParams({kind: "models", search: term, filter: "all", page: target, ...next});
    if (requestedSize.value) query.set("page_size", requestedSize.value);
    if (focus != null) query.set("focus", focus);
    const data = await admin.request(`${endpoint}?${query}`);
    if (target > 1 && !data.items.length) return await load(1, term, null, next);
    result.value = data;
    options.value = next;
    page.value = data.page ?? target;
    applied.value = term;
    model.value = data.items.find(row => row.id === focus) || data.items[0] || null;
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
function navigate(action) { if (!busy.value) admin.navigate(action); }
onMounted(() => load(1, "", props.focus));
</script>

<template>
  <AtlasLayout :page-size="result.page_size" @resize-page="resizePage" label="模型资源库"
    :page="page" :busy="busy" :selection="model?.id">
    <template #list>
      <AtlasHeader title="模型资源库" unit="模型" :total="result.total" />
      <AtlasSearch v-model="search" label="名称或编号" placeholder="名称或编号" :busy="busy" :applied="applied"
        @search="term => navigate(() => load(1, term.trim()))" />
      <div class="atlas-list" :key="page">
        <table class="table table-hover align-middle mb-0" aria-label="模型列表">
          <AtlasOptions :fields="fields" :options="options" :busy="busy"
            @apply="next => navigate(() => load(1, applied, null, next))" />
          <tbody>
            <tr v-for="row in result.items" :key="row.id" class="atlas-entry"
              :class="{'table-primary': model?.id === row.id}" @click="navigate(() => model = row)">
              <td class="small text-secondary">{{ row.id }}</td>
              <td>
                <button type="button" :disabled="busy" class="atlas-choice d-flex align-items-center gap-1"
                  :aria-label="'选择模型 ' + row.id" :aria-pressed="model?.id === row.id">
                  <PreviewImage v-if="row.images.length"
                    :src="modelImage(row.id, row.images.includes('avatar') ? 'avatar' : 'portrait')" alt="" compact />
                  <span :title="row.characters[0]?.name || row.links[0]?.name">{{ row.characters[0]?.name || row.links[0]?.name }}</span>
                </button>
              </td>
              <td class="text-end small">{{ row.pending ? '未关联' : '已关联' }}
                <small class="d-block text-secondary">{{ row.generated_avatar ? '补制头像' : row.images.length === 2 ? '完整' :
                  row.images.includes('portrait') ? '仅立绘' : row.images.length ? '仅头像' : '无资源' }}</small>
              </td>
              <td class="text-end small">{{ row.images.length }}</td>
              <td class="text-end small">{{ row.characters.length + row.links.length }}</td>
            </tr>
          </tbody>
        </table>
        <p v-if="!busy && !result.items.length" class="text-secondary text-center my-4">
          {{ applied ? "没有匹配记录" : "没有符合条件的模型" }}
        </p>
      </div>
      <Pagination v-if="result.total" :key="applied + ':' + JSON.stringify(options)" prefix="models" label="模型"
        :page="page" :pages="pages" :busy="busy" :load="number => load(number)" />
    </template>
    <section aria-label="模型详情">
      <p v-if="error" class="alert alert-danger" role="alert">{{ error }}</p>
      <ModelDetails v-if="model" :model="model" :busy="busy" @open="(kind, id) => emit('open', kind, id)" />
      <p v-else-if="!busy && !error" class="text-secondary">请选择模型</p>
    </section>
  </AtlasLayout>
</template>
