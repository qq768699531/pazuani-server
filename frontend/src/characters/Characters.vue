<script setup>
import { api } from "./api.js";
import { computed, inject, onMounted, ref } from "vue";
import CharacterEditor from "./CharacterEditor.vue";
import CharacterCard from "./CharacterCard.vue";
import { attributeName } from "./attributes.js";

const DEFAULT_PAGE_SIZE = 10;
const admin = inject("admin"), page = ref(1), search = ref(""), activeSearch = ref("");
const list = ref({characters: [], total: 0, page_size: DEFAULT_PAGE_SIZE});
const listLoading = ref(false), listError = ref("");
const pageInput = ref(""), jumpMessage = ref(""), jumpError = ref(false), jumpTone = ref("body-secondary");
let listRequest = 0, pendingQuery = null, failedQuery = null;
const id = ref(null);

const pageSize = computed(() => list.value.page_size || DEFAULT_PAGE_SIZE);
const totalPages = computed(() => Math.max(1, Math.ceil(list.value.total / pageSize.value)));
const rangeStart = computed(() => list.value.total === 0 ? 0 : (page.value - 1) * pageSize.value + 1);
const rangeEnd = computed(() => Math.min(list.value.total, rangeStart.value + list.value.characters.length - 1));

function setJumpMessage(text, tone = "danger") {
  jumpMessage.value = text;
  jumpTone.value = tone;
  jumpError.value = tone === "danger";
}
function clearJumpMessage() {
  jumpMessage.value = "";
  jumpTone.value = "body-secondary";
  jumpError.value = false;
}
async function loadList(target) {
  const requestedPage = target?.page ?? pendingQuery?.page ?? page.value;
  const requestedSearch = target?.search ?? pendingQuery?.search ?? activeSearch.value;
  pendingQuery = {page: requestedPage, search: requestedSearch};
  const requestId = ++listRequest;
  let currentPage = requestedPage;
  listLoading.value = true;
  listError.value = "";
  try {
    for (;;) {
      const result = await admin.request(`${api.characters}?search=${encodeURIComponent(requestedSearch)}&page=${currentPage}`);
      if (requestId !== listRequest) return;
      const size = Number(result.page_size) > 0 ? Number(result.page_size) : DEFAULT_PAGE_SIZE;
      const total = Number(result.total) > 0 ? Number(result.total) : 0;
      if (!result.characters.length && currentPage > 1) {
        const lastPage = Math.max(1, Math.ceil(total / size));
        const fallback = Math.min(currentPage - 1, lastPage);
        if (fallback < currentPage) {
          currentPage = fallback;
          continue;
        }
      }
      page.value = currentPage;
      activeSearch.value = requestedSearch;
      list.value = {...result, total, page: currentPage, page_size: size};
      pendingQuery = null;
      failedQuery = null;
      listLoading.value = false;
      return result;
    }
  } catch (error) {
    if (requestId === listRequest) {
      pendingQuery = null;
      failedQuery = {page: currentPage, search: requestedSearch};
      listLoading.value = false;
      listError.value = error.message;
      throw error;
    }
  }
}
function submitSearch() {
  if (listLoading.value) return;
  clearJumpMessage();
  pageInput.value = "";
  return admin.navigate(() => loadList({page: 1, search: search.value}));
}
function clearSearch() {
  if (listLoading.value) return;
  search.value = "";
  clearJumpMessage();
  pageInput.value = "";
  return admin.navigate(() => loadList({page: 1, search: ""}));
}
function goToPage(target) {
  if (listLoading.value) return;
  const next = Math.max(1, Math.min(totalPages.value, target));
  if (next === page.value) return;
  clearJumpMessage();
  pageInput.value = "";
  return admin.navigate(() => loadList({page: next}));
}
function jumpToPage() {
  if (listLoading.value) return;
  const raw = String(pageInput.value).trim();
  if (!raw) { setJumpMessage("请输入要跳转的页码"); return; }
  if (!/^\d+$/.test(raw) || Number(raw) < 1) { setJumpMessage("页码必须是正整数"); return; }
  if (!Number.isSafeInteger(Number(raw)) || Number(raw) > totalPages.value) {
    setJumpMessage(`页码超出范围，请输入 1–${totalPages.value} 之间的页码`);
    return;
  }
  const target = Number(raw);
  if (target === page.value) {
    setJumpMessage(`当前已在第 ${target} 页`, "body-secondary");
    return;
  }
  clearJumpMessage();
  return admin.navigate(async () => {
    if (listLoading.value) return;
    if (target > totalPages.value) {
      setJumpMessage(`页码超出范围，请输入 1–${totalPages.value} 之间的页码`);
      return;
    }
    if (target === page.value) {
      setJumpMessage(`当前已在第 ${target} 页`, "body-secondary");
      return;
    }
    await loadList({page: target});
    if (page.value === target) {
      pageInput.value = "";
      setJumpMessage(`已跳转到第 ${target} 页`, "success");
    }
  });
}
function retryList() {
  if (listLoading.value) return;
  const target = failedQuery || {page: page.value, search: activeSearch.value};
  return admin.navigate(() => loadList(target));
}
function openCharacter(characterId) {
  return admin.navigate(() => { id.value = characterId; });
}
onMounted(() => { loadList().catch(error => { admin.status.value = error.message; }); });
function saved() {
  void loadList().catch(error => { admin.status.value = error.message; });
}
function created() {
  void loadList().catch(error => { admin.status.value = `武将已新增，但刷新列表失败：${error.message}`; });
}
function deleted(characterId) {
  if (id.value === characterId) id.value = null;
  void loadList().catch(error => { admin.status.value = `武将已删除，但刷新列表失败：${error.message}`; });
}
</script>

<template>
  <div class="layout character-workspace">
    <section class="character-list-panel list-panel" aria-labelledby="character-list-title" :aria-busy="listLoading">
      <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-3">
        <div>
          <h2 id="character-list-title" class="mb-1">武将图鉴</h2>
          <p class="small text-body-secondary mb-0">每页最多 {{ pageSize }} 个武将；支持按名称或精确 ID 查找全部记录。</p>
        </div>
        <span class="badge text-bg-secondary">{{ list.total }}</span>
      </div>

      <div id="list-panel-list">
        <form class="character-search mb-3" role="search" @submit.prevent="submitSearch">
          <label class="form-label" for="character-search">名称或 ID</label>
          <div class="input-group input-group-sm">
            <input id="character-search" v-model="search" class="form-control" maxlength="100"
              placeholder="输入名称或精确武将 ID" :disabled="listLoading">
            <button class="btn btn-primary" type="submit" :disabled="listLoading">搜索</button>
            <button v-if="search || activeSearch" class="btn btn-outline-secondary" type="button" :disabled="listLoading" @click="clearSearch">清除</button>
          </div>
        </form>

        <p class="small text-body-secondary mb-2" aria-live="polite">
          <template v-if="activeSearch">筛选“{{ activeSearch }}”：</template>
          共 {{ list.total }} 个武将 · 第 {{ page }} / {{ totalPages }} 页
          <template v-if="list.total">（当前显示 {{ rangeStart }}–{{ rangeEnd }}）</template>
        </p>

        <div v-if="listLoading" class="alert alert-info py-2 px-3 small mb-2" role="status" aria-live="polite">
          正在加载武将列表…
        </div>
        <div v-else-if="listError" class="alert alert-danger py-2 px-3 small mb-2 d-flex flex-wrap align-items-center gap-2" role="alert">
          <span class="flex-grow-1">加载武将列表失败：{{ listError }}</span>
          <button class="btn btn-sm btn-outline-danger" type="button" @click="retryList">重试</button>
        </div>

        <div v-if="!list.characters.length && !listLoading && !listError" class="empty-state text-center border rounded-3 p-4 my-3">
          <p class="fw-semibold mb-1">{{ activeSearch ? '未找到匹配的武将' : '暂无武将定义' }}</p>
          <p class="small text-body-secondary mb-3">
            {{ activeSearch ? `没有名称或 ID 匹配“${activeSearch}”的武将。` : '当前数据库中没有可显示的武将记录。' }}
          </p>
          <button v-if="activeSearch" class="btn btn-outline-primary btn-sm" type="button" @click="clearSearch">清除筛选</button>
        </div>

        <div v-else class="character-list" role="list" aria-label="武将列表">
          <CharacterCard v-for="character in list.characters" :key="character.id" role="listitem"
            :character="character" :attribute-label="attributeName(character.attribute)"
            :active="id === character.id" @open="openCharacter(character.id)" />
        </div>

        <div v-if="list.total > 0" class="paging" aria-label="武将列表分页">
          <div class="btn-group btn-group-sm" role="group" aria-label="分页操作">
            <button class="btn btn-outline-secondary" type="button" :disabled="listLoading || page <= 1" @click="goToPage(1)">首页</button>
            <button class="btn btn-outline-secondary" type="button" :disabled="listLoading || page <= 1" @click="goToPage(page - 1)">上一页</button>
            <button class="btn btn-outline-secondary" type="button" :disabled="listLoading || page >= totalPages" @click="goToPage(page + 1)">下一页</button>
            <button class="btn btn-outline-secondary" type="button" :disabled="listLoading || page >= totalPages" @click="goToPage(totalPages)">末页</button>
          </div>
          <span class="small text-body-secondary">第 {{ page }} / {{ totalPages }} 页 · 每页最多 {{ pageSize }} 个</span>
          <form class="page-jump" aria-label="跳转页码" @submit.prevent="jumpToPage">
            <label class="form-label" for="character-page-input">跳转到</label>
            <div class="input-group input-group-sm page-jump-control">
              <input id="character-page-input" v-model="pageInput" class="form-control" type="text" inputmode="numeric"
                autocomplete="off" placeholder="页码" :aria-invalid="jumpError" aria-describedby="character-page-feedback"
                :disabled="listLoading" @input="clearJumpMessage">
              <span class="input-group-text">/ {{ totalPages }}</span>
              <button class="btn btn-outline-primary" type="submit" :disabled="listLoading" @click.prevent="jumpToPage">跳转</button>
            </div>
          </form>
        </div>
        <p v-if="list.total > 0" id="character-page-feedback" class="small mt-1 mb-0" :class="`text-${jumpTone}`"
          :role="jumpError ? 'alert' : 'status'" aria-live="polite">{{ jumpMessage }}</p>
      </div>

    </section>
    <CharacterEditor v-if="id !== null" :key="id" :id="id" @saved="saved"
      @created="created" @deleted="deleted" />
    <section v-else class="empty-state detail-placeholder text-center"><h2>武将详情</h2><p class="text-body-secondary mb-0">从左侧图鉴中选择武将以编辑；详细信息将在标签页中分组显示。</p></section>
  </div>
</template>
