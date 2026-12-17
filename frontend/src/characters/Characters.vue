<script setup>
import { api } from "./api.js";
import { computed, inject, onMounted, reactive, ref } from "vue";
import { AutosaveQueue } from "../autosave.js";
import { unsigned } from "../context.js";
import CharacterEditor from "./CharacterEditor.vue";
import CharacterCard from "./CharacterCard.vue";

const DEFAULT_PAGE_SIZE = 10;
const admin = inject("admin"), page = ref(1), search = ref(""), activeSearch = ref("");
const list = ref({characters: [], total: 0, page_size: DEFAULT_PAGE_SIZE});
const listLoading = ref(false), listError = ref("");
const pageInput = ref(""), jumpMessage = ref(""), jumpError = ref(false), jumpTone = ref("body-secondary");
let listRequest = 0, pendingQuery = null, failedQuery = null;
const listTab = ref("list");
const id = ref(null), editorVersion = ref(0), choices = ref([]), selected = reactive(new Map());
const stars = ref([]), starBusy = ref(false);
const batch = reactive({attribute: "", skill_1: "", skill_2: "", collection_start: "", collection_visible: "", confirmed: false});
const star = reactive({id: "", level: "", confirmed: false});
let starValues = new Map(), starBase = {id: "", level: "", confirmed: false};
const emptyBatch = () => ({ids: [], attribute: "", skill_1: "", skill_2: "", collection_start: "", collection_visible: "", confirmed: false});
let batchBase = emptyBatch();
const attributes = ["FLAME", "ICE", "STORM", "HOLY", "MAGIC"];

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
async function loadStars() {
  stars.value = (await admin.request(api.stars)).stars;
  starValues = new Map(stars.value.map(row => [row.rarity_id, row.star_level]));
}
onMounted(() => { loadList().catch(error => { admin.status.value = error.message; }); loadStars().catch(error => { admin.status.value = error.message; }); });
function selection(character, checked) {
  if (checked) selected.set(character.id, character.revision); else selected.delete(character.id);
  batch.confirmed = false;
  stageBatch();
}
function stageBatch() {
  const desired = {ids: Array.from(selected, ([id, revision]) => ({id, revision})),
    attribute: String(batch.attribute), skill_1: String(batch.skill_1), skill_2: String(batch.skill_2),
    collection_start: String(batch.collection_start), collection_visible: String(batch.collection_visible), confirmed: batch.confirmed};
  const entry = admin.queue.entries.get("batch");
  if (!desired.confirmed && !entry) return;
  if (!desired.confirmed && !entry.inFlight) {
    admin.queue.discard("batch");
    batchBase = emptyBatch();
    return;
  }
  admin.queue.stage("batch", batchBase, desired, null, async (_base, next) => {
    if (!next.confirmed || !next.ids.length || next.ids.length > 100) throw new Error("请确认 1 至 100 个武将的批量修改");
    const fields = {};
    for (const key of ["attribute", "skill_1", "skill_2"]) if (next[key] !== "") fields[key] = unsigned(next[key], key);
    if (next.collection_visible !== "") fields.collection_visible = next.collection_visible === "true";
    const start = next.collection_start === "" ? null : unsigned(next.collection_start, "图鉴起始 ID");
    if (start !== null && start + next.ids.length - 1 > 2147483647) throw new Error("批量图鉴 ID 超出范围");
    if (!Object.keys(fields).length && start === null) throw new Error("请选择批量修改字段");
    return (await admin.post(api.characters, {changes: next.ids.map((row, index) => ({
      id: row.id, expected: row.revision, ...fields, ...(start === null ? {} : {collection_no: start + index})
    }))})).revisions;
  }, (saved, revisions) => {
    batchBase = saved;
    for (const [key, revision] of Object.entries(revisions)) if (selected.has(Number(key))) selected.set(Number(key), revision);
    const pending = admin.queue.entries.get("batch");
    if (pending && !pending.desired.confirmed) admin.queue.entries.delete("batch");
    if (pending && !AutosaveQueue.equal(pending.desired, saved)) {
      for (const row of pending.desired.ids) {
        const previous = saved.ids.find(item => item.id === row.id);
        if (previous && row.revision === previous.revision) row.revision = revisions[String(row.id)];
      }
    } else {
      selected.clear();
      Object.assign(batch, {attribute: "", skill_1: "", skill_2: "", collection_start: "", collection_visible: "", confirmed: false});
      batchBase = emptyBatch();
    }
    if (id.value !== null && Object.hasOwn(revisions, String(id.value))
        && !admin.queue.entries.has(`character:${id.value}`)
        && !admin.queue.entries.has(`character-statistics:${id.value}`)) editorVersion.value++;
    void loadList().catch(error => { admin.status.value = error.message; });
  });
}
function stageStar() {
  const desired = {id: String(star.id), level: String(star.level), confirmed: star.confirmed};
  if (!/^\d+$/.test(desired.id) || !starValues.has(Number(desired.id))) return;
  const entry = admin.queue.entries.get("star-editor");
  if (!desired.confirmed && !entry) return;
  if (!desired.confirmed && !entry.inFlight) {
    admin.queue.discard("star-editor");
    starBase = {id: "", level: "", confirmed: false};
    return;
  }
  admin.queue.stage("star-editor", starBase, desired, null, async (_base, next) => {
    if (!next.confirmed) throw new Error("请确认星级定义修改");
    const rarity = unsigned(next.id, "稀有度"), level = unsigned(next.level, "星数");
    if (!level) throw new Error("星数必须大于零");
    if (!starValues.has(rarity)) throw new Error("星级定义不存在，请显式新增");
    await admin.post(api.stars, {rarity_id: rarity, star_level: level, expected: starValues.get(rarity)});
    return {rarity, level};
  }, (saved, result) => {
    starBase = saved;
    starValues.set(result.rarity, result.level);
    void loadStars().catch(error => { admin.status.value = error.message; });
    if (id.value !== null && !admin.queue.entries.has(`character:${id.value}`)
        && !admin.queue.entries.has(`character-statistics:${id.value}`)) editorVersion.value++;
  });
}
async function createStar() {
  if (starBusy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  try {
    const rarity = unsigned(star.id, "稀有度"), level = unsigned(star.level, "星数");
    if (!level || starValues.has(rarity)) throw new Error("请输入新稀有度和大于零的星数");
    if (!confirm(`确定新增稀有度 ${rarity} 的星级定义？`)) return;
    starBusy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.stars, {rarity_id: rarity, star_level: level, expected: null});
    await loadStars();
    admin.status.value = "星级定义已新增";
  } catch (error) { admin.status.value = error.message; }
  finally { starBusy.value = false; admin.definitionBusy.value = false; }
}
async function deleteStar(row) {
  if (starBusy.value || admin.definitionBusy.value) return;
  if (admin.queue.pending()) { admin.status.value = "请先保存未完成的修改"; return; }
  if (!confirm(`确定删除稀有度 ${row.rarity_id} 的星级定义？`)) return;
  try {
    starBusy.value = true;
    admin.definitionBusy.value = true;
    await admin.post(api.starDelete, {rarity_id: row.rarity_id, expected: row.star_level});
    await loadStars();
    admin.status.value = "星级定义已删除";
  } catch (error) { admin.status.value = error.message; }
  finally { starBusy.value = false; admin.definitionBusy.value = false; }
}
function saved(characterId, revision) {
  if (selected.has(characterId)) selected.set(characterId, revision);
  void loadList().catch(error => { admin.status.value = error.message; });
}
function created() {
  void loadList().catch(error => { admin.status.value = `武将已新增，但刷新列表失败：${error.message}`; });
}
function deleted(characterId) {
  selected.delete(characterId);
  if (id.value === characterId) id.value = null;
  void loadList().catch(error => { admin.status.value = `武将已删除，但刷新列表失败：${error.message}`; });
}
</script>

<template>
  <div class="layout character-workspace">
    <section class="character-list-panel" aria-labelledby="character-list-title" :aria-busy="listLoading">
      <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-3">
        <div>
          <h2 id="character-list-title" class="mb-1">武将图鉴</h2>
          <p class="small text-body-secondary mb-0">每页最多 {{ pageSize }} 个武将；支持按名称或精确 ID 查找全部记录。</p>
        </div>
        <span class="badge text-bg-light border align-self-center">已勾选 {{ selected.size }} 个</span>
      </div>

      <nav class="nav nav-tabs list-tabs mb-3" role="tablist" aria-label="图鉴列表功能">
        <button id="list-tab-list" class="nav-link" :class="{active: listTab === 'list'}" type="button" role="tab"
          :aria-selected="listTab === 'list'" aria-controls="list-panel-list" @click="listTab = 'list'">
          武将列表 <span class="badge text-bg-secondary ms-1">{{ list.total }}</span>
        </button>
        <button id="list-tab-batch" class="nav-link" :class="{active: listTab === 'batch'}" type="button" role="tab"
          :aria-selected="listTab === 'batch'" aria-controls="list-panel-batch" @click="listTab = 'batch'">
          批量操作 <span class="badge text-bg-secondary ms-1">{{ selected.size }}</span>
        </button>
      </nav>

      <div v-show="listTab === 'list'" id="list-panel-list" class="tab-pane"
        :class="{active: listTab === 'list'}" role="tabpanel" aria-labelledby="list-tab-list">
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
            :character="character" :attribute-label="attributes[character.attribute] ?? String(character.attribute)"
            :selected="selected.has(character.id)" :active="id === character.id"
            @select="selection(character, $event)" @open="openCharacter(character.id)" />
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

      <div v-show="listTab === 'batch'" id="list-panel-batch" class="tab-pane"
        :class="{active: listTab === 'batch'}" role="tabpanel" aria-labelledby="list-tab-batch">
        <fieldset class="panel-card batch-panel">
          <legend>批量修改已勾选武将</legend>
          <p class="small text-body-secondary">已勾选 {{ selected.size }} 个武将。请在“武将列表”标签页勾选，再在此设置字段并确认；切换标签不会丢失未保存的修改。</p>
          <div class="row g-3">
            <label class="col-12 col-md-6">属性
              <select v-model="batch.attribute" @change="stageBatch"><option value="">不修改</option><option v-for="(name, n) in attributes" :key="n" :value="n">{{ name }}</option></select>
            </label>
            <label class="col-12 col-md-6">图鉴起始 ID
              <input v-model="batch.collection_start" type="number" min="0" max="2147483647" @input="stageBatch">
            </label>
            <label class="col-12 col-md-6">图鉴显示
              <select v-model="batch.collection_visible" @change="stageBatch"><option value="">不修改</option><option value="true">显示</option><option value="false">隐藏</option></select>
            </label>
            <label v-for="n in 2" :key="n" class="col-12 col-md-6">普通技能 {{ n }}
              <select v-model="batch[`skill_${n}`]" @change="stageBatch"><option value="">不修改</option>
                <option v-for="choice in choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">{{ choice.name }}（记录 {{ choice.id }}）</option>
              </select>
            </label>
          </div>
          <p class="small text-body-secondary mb-2">填写后按勾选顺序递增分配图鉴 ID；冲突会整批拒绝。</p>
          <div class="form-check mb-3">
            <input id="batch-confirmed" v-model="batch.confirmed" class="form-check-input" type="checkbox" @change="stageBatch">
            <label class="form-check-label" for="batch-confirmed">确认对已勾选武将应用以上字段</label>
          </div>
          <button class="btn btn-outline-primary btn-sm" type="button" @click="listTab = 'list'">返回列表勾选</button>
        </fieldset>
      </div>

      <form class="star-form" @submit.prevent><fieldset class="panel-card"><legend>新增或修改星级定义</legend>
        <p class="small text-body-secondary">修改已有稀有度会影响所有使用该稀有度的武将；这些编号是本地定义。</p>
        <div class="row g-3">
          <label class="col-12 col-sm-6">稀有度 ID <input v-model="star.id" type="number" min="0" max="2147483647" :disabled="starBusy || admin.queue.entries.has('star-editor')" @input="stageStar"></label>
          <label class="col-12 col-sm-6">星数 <input v-model="star.level" type="number" min="1" max="2147483647" @input="stageStar"></label>
        </div>
        <div class="form-check my-2">
          <input id="star-confirmed" v-model="star.confirmed" class="form-check-input" type="checkbox" @change="stageStar">
          <label class="form-check-label" for="star-confirmed">确认自动保存已有星级定义的修改</label>
        </div>
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="starBusy" @click="createStar">新增星级定义</button>
        <ul class="star-list mt-3"><li v-for="row in stars" :key="row.rarity_id">
          <span class="flex-grow-1">稀有度 {{ row.rarity_id }}：{{ row.star_level }} 星</span>
          <button class="btn btn-outline-danger btn-sm" type="button" :disabled="starBusy" @click="deleteStar(row)">删除</button>
        </li></ul>
        <p class="small text-body-secondary mb-0">存在玩家数据或抽卡历史时暂不支持删除；被武将或剧情角色引用的定义也不能删除。</p>
      </fieldset></form>
    </section>
    <CharacterEditor v-if="id !== null" :key="`${id}:${editorVersion}`" :id="id" @saved="saved" @choices="choices = $event"
      @created="created" @deleted="deleted" />
    <section v-else class="empty-state detail-placeholder text-center"><h2>武将详情</h2><p class="text-body-secondary mb-0">从左侧图鉴中选择武将以编辑；详细信息将在标签页中分组显示。</p></section>
  </div>
</template>
