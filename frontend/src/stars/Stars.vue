<script setup>
import { computed, inject, onMounted, reactive, ref } from "vue";
import { unsigned } from "../context.js";
import { api } from "./api.js";
import StarDefinitionRow from "./StarDefinitionRow.vue";

const DEFAULT_PAGE_SIZE = 50;
const emit = defineEmits(["changed"]);
const admin = inject("admin");
const page = ref(1), search = ref(""), activeSearch = ref("");
const list = ref({ stars: [], total: 0, page_size: DEFAULT_PAGE_SIZE });
const busy = ref(false);
const create = reactive({ star_level: "" });

const pageSize = computed(() => list.value.page_size || DEFAULT_PAGE_SIZE);
const totalPages = computed(() => Math.max(1, Math.ceil(list.value.total / pageSize.value)));
const rangeStart = computed(() => list.value.total === 0 ? 0 : (page.value - 1) * pageSize.value + 1);
const rangeEnd = computed(() => Math.min(list.value.total, rangeStart.value + list.value.stars.length - 1));

async function loadList() {
  const requested = page.value;
  if (activeSearch.value) {
    const { stars } = await admin.request(api.stars);
    const matches = stars.filter(row => String(row.star_level) === activeSearch.value);
    const size = pageSize.value;
    page.value = Math.min(requested, Math.max(1, Math.ceil(matches.length / size)));
    list.value = { stars: matches.slice((page.value - 1) * size, page.value * size),
      total: matches.length, page_size: size };
    return;
  }
  const result = await admin.request(`${api.stars}?search=&page=${requested}`);
  const size = Number(result.page_size) > 0 ? Number(result.page_size) : DEFAULT_PAGE_SIZE;
  if (!result.stars.length && requested > 1) {
    const lastPage = Math.max(1, Math.ceil(result.total / size));
    page.value = Math.min(requested - 1, lastPage);
    if (page.value !== requested) return loadList();
  }
  list.value = { ...result, page_size: size };
}
function submitSearch() {
  return admin.navigate(() => { activeSearch.value = search.value; page.value = 1; return loadList(); });
}
function clearSearch() {
  return admin.navigate(() => { search.value = ""; activeSearch.value = ""; page.value = 1; return loadList(); });
}
function goToPage(target) {
  const next = Math.max(1, Math.min(totalPages.value, target));
  if (next === page.value) return;
  return admin.navigate(() => { page.value = next; return loadList(); });
}
function refresh() {
  return admin.navigate(loadList);
}
function updateRow(row) {
  list.value = {
    ...list.value,
    stars: list.value.stars.map(item => item.star_id === row.star_id
      ? { ...item, star_level: row.star_level } : item),
  };
}
function saved(row) {
  updateRow(row);
  emit("changed");
}
function reloaded(row) {
  updateRow(row);
}
async function createStar() {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    const level = unsigned(create.star_level, "星数");
    if (!level) throw new Error("星数必须大于零");
    if (!confirm(`确定新增 ${level} 星？`)) return;
    busy.value = true;
    admin.definitionBusy.value = true;
    const { stars } = await admin.request(api.stars);
    const used = new Set(stars.map(row => row.star_id));
    let starId = level;
    if (used.has(starId)) {
      starId = 1;
      while (used.has(starId)) starId++;
    }
    await admin.post(api.stars, { star_id: starId, star_level: level, expected: null });
    create.star_level = "";
    emit("changed");
    try {
      await loadList();
    } catch (error) {
      admin.status.value = `${level} 星已新增，但刷新列表失败：${error.message}`;
      return;
    }
    admin.status.value = `${level} 星已新增`;
  } catch (error) {
    admin.status.value = `新增星级定义失败：${error.message}`;
  } finally {
    busy.value = false;
    admin.definitionBusy.value = false;
  }
}
async function deleteStar(row) {
  if (busy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  if (!confirm(`确定删除 ${row.star_level} 星？此操作无法撤销。`)) return;
  try {
    busy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.starDelete, { star_id: row.star_id, expected: row.star_level });
    emit("changed");
    try {
      await loadList();
    } catch (error) {
      admin.status.value = `${row.star_level} 星已删除，但刷新列表失败：${error.message}`;
      return;
    }
    admin.status.value = `${row.star_level} 星已删除`;
  } catch (error) {
    admin.status.value = `删除星级定义失败：${error.message}`;
  } finally {
    busy.value = false;
    admin.definitionBusy.value = false;
  }
}
onMounted(() => {
  loadList().catch(error => { admin.status.value = error.message; });
});
</script>

<template>
  <section class="list-panel" aria-labelledby="stars-title">
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-3">
      <h2 id="stars-title" class="mb-1">星级定义</h2>
      <button class="btn btn-outline-secondary btn-sm" type="button" :disabled="busy" @click="refresh">刷新</button>
    </div>

    <form class="character-search mb-3" role="search" @submit.prevent="submitSearch">
      <label class="form-label" for="star-search">星数</label>
      <div class="input-group input-group-sm">
        <input id="star-search" v-model="search" class="form-control" maxlength="100"
          placeholder="输入星数精确查找">
        <button class="btn btn-primary" type="submit">搜索</button>
        <button v-if="search || activeSearch" class="btn btn-outline-secondary" type="button" @click="clearSearch">清除</button>
      </div>
    </form>

    <p class="small text-body-secondary mb-2" aria-live="polite">
      <template v-if="activeSearch">筛选“{{ activeSearch }}”：</template>
      共 {{ list.total }} 条星级定义 · 第 {{ page }} / {{ totalPages }} 页
      <template v-if="list.total">（当前显示 {{ rangeStart }}–{{ rangeEnd }}）</template>
    </p>

    <div v-if="!list.stars.length" class="empty-state text-center border rounded-3 p-4 my-3">
      <p class="fw-semibold mb-1">{{ activeSearch ? '未找到匹配的星级定义' : '暂无星级定义' }}</p>
      <p class="small text-body-secondary mb-0">
        {{ activeSearch ? `没有星数精确匹配“${activeSearch}”的星级定义。` : '当前数据库中没有星级定义，可在下方确认后新增。' }}
      </p>
      <button v-if="activeSearch" class="btn btn-outline-primary btn-sm mt-3" type="button" @click="clearSearch">清除筛选</button>
    </div>

    <div v-else class="star-definitions d-grid gap-2" role="list" aria-label="星级定义列表">
      <StarDefinitionRow v-for="row in list.stars" :key="row.star_id" :row="row" :disabled="busy"
        @delete="deleteStar" @saved="saved" @reloaded="reloaded" />
    </div>

    <div v-if="list.total > 0" class="paging" aria-label="星级定义分页">
      <div class="btn-group btn-group-sm" role="group" aria-label="分页操作">
        <button class="btn btn-outline-secondary" type="button" :disabled="page <= 1" @click="goToPage(1)">首页</button>
        <button class="btn btn-outline-secondary" type="button" :disabled="page <= 1" @click="goToPage(page - 1)">上一页</button>
        <button class="btn btn-outline-secondary" type="button" :disabled="page >= totalPages" @click="goToPage(page + 1)">下一页</button>
        <button class="btn btn-outline-secondary" type="button" :disabled="page >= totalPages" @click="goToPage(totalPages)">末页</button>
      </div>
      <span class="small text-body-secondary">第 {{ page }} / {{ totalPages }} 页 · 每页最多 {{ pageSize }} 条</span>
    </div>

    <form class="star-create mt-4" @submit.prevent="createStar">
      <fieldset class="panel-card" :disabled="busy">
        <legend>新增星级定义</legend>
        <div class="row g-3">
          <label class="col-12 col-sm-6">星数
            <input v-model="create.star_level" class="form-control" type="number" min="1" max="2147483647" required>
          </label>
        </div>
        <button class="btn btn-outline-primary btn-sm mt-3" type="submit" :disabled="busy">新增星级定义</button>
      </fieldset>
    </form>
    <p class="small text-body-secondary mb-0">存在玩家数据或抽卡历史时暂不支持删除；被武将或剧情角色引用的定义也不能删除。</p>
  </section>
</template>
