<script setup>
import AtlasOptions from "../shared/AtlasOptions.vue";
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasSearch from "../shared/AtlasSearch.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import NewCharacter from "./NewCharacter.vue";
import { api } from "./api.js";
import { computed, inject, onMounted, ref } from "vue";
import CharacterEditor from "./CharacterEditor.vue";
import CharacterCard from "./CharacterCard.vue";
import { querySuffix } from "../shared/atlasOptions.js";
import { ATTRIBUTES, attributeName } from "./attributes.js";

const props = defineProps({focus: Number});
const creating = ref(false), pagination = ref(null), editor = ref(null);
const DEFAULT_PAGE_SIZE = 10;
const admin = inject("admin"), page = ref(1), search = ref(""), activeSearch = ref("");
const options = ref({});
const fields = {id: {label: "武将 ID"}, name: {label: "名称"}, collection_no: {label: "图鉴号"},
  attribute: {label: "属性", choices: ATTRIBUTES},
  star_level: {label: "星级", choices: Object.fromEntries([1, 2, 3, 4, 5, 6, 7].map(n => [n, n + "星"]))}};
const filtered = computed(() => options.value.attribute != null || options.value.star_level != null);
const list = ref({characters: [], total: 0, page_size: DEFAULT_PAGE_SIZE});
const listLoading = ref(false), listError = ref("");
const busy = computed(() => listLoading.value || admin.definitionBusy.value);
let listRequest = 0, pendingQuery = null, failedQuery = null;
const id = ref(null);

const pageSize = computed(() => list.value.page_size || DEFAULT_PAGE_SIZE);
const totalPages = computed(() => Math.max(1, Math.ceil(list.value.total / pageSize.value)));

async function loadList(target) {
  const requestedPage = target?.page ?? pendingQuery?.page ?? page.value;
  const requestedSearch = target?.search ?? pendingQuery?.search ?? activeSearch.value;
  const next = target?.options ?? pendingQuery?.options ?? options.value;
  pendingQuery = {page: requestedPage, search: requestedSearch, options: next};
  const requestId = ++listRequest;
  let currentPage = requestedPage;
  listLoading.value = true;
  listError.value = "";
  try {
    for (;;) {
      const focus = target?.focus != null ? `&focus=${target.focus}` : "";
      const limit = requestedSize.value ? `&page_size=${requestedSize.value}` : "";
      const result = await admin.request(`${api.characters}?search=${encodeURIComponent(requestedSearch)}&page=${currentPage}${focus}${limit}${querySuffix(next)}`);
      if (requestId !== listRequest) return;
      const size = Number(result.page_size) > 0 ? Number(result.page_size) : DEFAULT_PAGE_SIZE;
      const total = Number(result.total) > 0 ? Number(result.total) : 0;
      if (!result.characters.length && currentPage > 1) {
        const lastPage = Math.max(1, Math.ceil(total / size));
        currentPage = Math.min(currentPage - 1, lastPage);
        continue;
      }
      currentPage = result.page ?? currentPage;
      if (target?.focus != null) id.value = target.focus;
      page.value = currentPage;
      activeSearch.value = requestedSearch;
      options.value = next;
      list.value = {...result, total, page: currentPage, page_size: size};
      pendingQuery = null;
      failedQuery = null;
      listLoading.value = false;
      return result;
    }
  } catch (error) {
    if (requestId === listRequest) {
      pendingQuery = null;
      failedQuery = {page: currentPage, search: requestedSearch, options: next, focus: target?.focus};
      listLoading.value = false;
      listError.value = error.message;
      throw error;
    }
  }
}
const requestedSize = ref(null);
function resizePage(size, target) {
  requestedSize.value = size;
  void loadList({page: target}).catch(error => { admin.status.value = error.message; });
}
function submitSearch(term, next = options.value) {
  if (listLoading.value) return;
  pagination.value?.reset();
  return admin.navigate(() => loadList({page: 1, search: term, options: next}));
}
function retryList() {
  if (listLoading.value) return;
  const target = failedQuery || {page: page.value, search: activeSearch.value};
  return admin.navigate(() => loadList(target));
}
function openCharacter(characterId) {
  return admin.navigate(() => { creating.value = false; id.value = characterId; });
}
async function created(identifier) {
  creating.value = false;
  search.value = "";
  id.value = identifier;
  await loadList({focus: identifier, search: "", page: 1, options: {}}).catch(error => { admin.status.value = error.message; });
}
onMounted(() => { loadList({focus: props.focus}).catch(error => { admin.status.value = error.message; }); });
function saved() {
  void loadList().catch(error => { admin.status.value = error.message; });
}
function deleted(characterId) {
  if (id.value === characterId) id.value = null;
  void loadList().catch(error => { admin.status.value = `武将已删除，但刷新列表失败：${error.message}`; });
}
</script>

<template>
  <AtlasLayout :page-size="pageSize" @resize-page="resizePage" label="武将图鉴" list-class="character-list-panel" :page="page" :selection="id" :busy="listLoading">
    <template #list>
      <AtlasHeader title="武将图鉴" heading-id="character-list-title" unit="武将" :total="list.total">
        <template v-if="creating">
          <button class="btn btn-sm btn-primary" type="submit" form="new-character" :disabled="busy || !editor?.ready">创建武将</button>
          <button class="btn btn-sm btn-outline-secondary" :disabled="busy" @click="admin.navigate(() => creating = false)">取消</button>
        </template>
        <template v-else>
          <button class="btn btn-sm btn-primary" :disabled="busy || !admin.canSave.value" @click="admin.queue.tick()">保存</button>
          <button class="btn btn-sm btn-outline-primary" :disabled="busy" @click="admin.navigate(() => creating = true)">新增武将</button>
          <button class="btn btn-sm btn-outline-danger" :disabled="busy || !editor?.ready" @click="editor.deleteCharacter()">删除武将</button>
        </template>
      </AtlasHeader>
      <AtlasSearch v-model="search" input-id="character-search" label="查找武将" :busy="listLoading"
        :applied="activeSearch" placeholder="名称、武将 ID 或图鉴号 No.5382" @search="submitSearch" />
      <AtlasOptions :fields="fields" :options="options" :busy="busy" @apply="submitSearch(activeSearch, $event)" />
      <div v-if="listLoading" class="visually-hidden" role="status" aria-live="polite">
        正在加载武将列表…
      </div>
      <div v-else-if="listError" class="alert alert-danger py-2 px-3 small mb-2 d-flex flex-wrap align-items-center gap-2" role="alert">
        <span class="flex-grow-1">加载武将列表失败：{{ listError }}</span>
        <button class="btn btn-sm btn-outline-danger" type="button" @click="retryList">重试</button>
      </div>

      <div v-if="!list.characters.length && !listLoading && !listError" class="empty-state text-center py-3">
        <p class="fw-semibold mb-1">{{ activeSearch || filtered ? '未找到匹配的武将' : '暂无武将定义' }}</p>
        <p class="small text-body-secondary mb-3">
          {{ filtered ? '没有符合当前筛选条件的武将。' : activeSearch ? `没有名称、武将 ID 或图鉴号匹配“${activeSearch}”的武将。` : '当前数据库中没有可显示的武将记录。' }}
        </p>
        <button v-if="activeSearch || filtered" class="btn btn-outline-primary btn-sm" type="button" @click="search = ''; submitSearch('', {})">清除筛选</button>
      </div>

      <div v-else class="atlas-list">
        <table class="table table-hover align-middle mb-0" aria-label="武将列表">
          <thead><tr><th>ID</th><th>名称</th><th class="text-end">图鉴号</th><th class="text-end">属性 / 星级</th></tr></thead>
          <tbody>
            <CharacterCard v-for="character in list.characters" :key="character.id"
              :character="character" :attribute-label="attributeName(character.attribute)"
              :active="id === character.id" @open="openCharacter(character.id)" />
          </tbody>
        </table>
      </div>

      <Pagination v-if="list.total" ref="pagination" prefix="character" label="武将" :page="page"
        :pages="totalPages" :busy="listLoading" :load="number => loadList({page: number})" />
    </template>
    <NewCharacter v-if="creating" ref="editor" @created="created" />
    <CharacterEditor v-else-if="id !== null" ref="editor" :id="id" @saved="saved" @deleted="deleted" />
    <section v-else aria-label="武将详情"><p class="text-body-secondary text-center py-5">请选择左侧武将</p></section>
  </AtlasLayout>
</template>
