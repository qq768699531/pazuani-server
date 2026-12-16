<script setup>
import { inject, onMounted, reactive, ref } from "vue";
import { AutosaveQueue } from "../autosave.js";
import { unsigned } from "../context.js";
import CharacterEditor from "./CharacterEditor.vue";

const admin = inject("admin"), page = ref(1), search = ref(""), list = ref({characters: [], total: 0, page_size: 50});
const id = ref(null), editorVersion = ref(0), choices = ref([]), selected = reactive(new Map());
const stars = ref([]), starBusy = ref(false);
const batch = reactive({attribute: "", skill_1: "", skill_2: "", collection_start: "", collection_visible: "", confirmed: false});
const star = reactive({id: "", level: "", confirmed: false});
let starValues = new Map(), starBase = {id: "", level: "", confirmed: false};
const emptyBatch = () => ({ids: [], attribute: "", skill_1: "", skill_2: "", collection_start: "", collection_visible: "", confirmed: false});
let batchBase = emptyBatch();
const attributes = ["FLAME", "ICE", "STORM", "HOLY", "MAGIC"];

async function loadList() {
  list.value = await admin.request(`/admin/api/characters?search=${encodeURIComponent(search.value)}&page=${page.value}`);
}
async function loadStars() {
  stars.value = (await admin.request("/admin/api/stars")).stars;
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
    return (await admin.post("/admin/api/characters", {changes: next.ids.map((row, index) => ({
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
    await admin.post("/admin/api/stars", {rarity_id: rarity, star_level: level, expected: starValues.get(rarity)});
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
    await admin.post("/admin/api/stars", {rarity_id: rarity, star_level: level, expected: null});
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
    await admin.post("/admin/api/star-delete", {rarity_id: row.rarity_id, expected: row.star_level});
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
  <div class="layout">
    <section>
      <h2>武将列表</h2>
      <form @submit.prevent="admin.navigate(() => { page = 1; return loadList(); })">
        <label>名称或 ID <input v-model="search" maxlength="100"></label><button class="btn btn-outline-primary btn-sm">搜索</button>
      </form>
      <p>共 {{ list.total }} 个武将；已勾选 {{ selected.size }} 个</p>
      <ul><li v-for="character in list.characters" :key="character.id">
        <input type="checkbox" :checked="selected.has(character.id)" :aria-label="`选择 ${character.id} ${character.name}`" @change="selection(character, $event.target.checked)">
        <button class="btn btn-outline-primary btn-sm" type="button" @click="admin.navigate(() => id = character.id)">{{ character.id }} {{ character.name }} · 图鉴 {{ character.collection_no }}{{ character.collection_visible ? '' : '（隐藏）' }} · {{ character.star_level }}星 · {{ attributes[character.attribute] ?? character.attribute }}</button>
      </li></ul>
      <div class="paging"><button class="btn btn-outline-primary btn-sm" type="button" :disabled="page <= 1" @click="admin.navigate(() => { page--; return loadList(); })">上一页</button>
        <span>第 {{ page }} 页</span><button class="btn btn-outline-primary btn-sm" type="button" :disabled="page * list.page_size >= list.total" @click="admin.navigate(() => { page++; return loadList(); })">下一页</button></div>
      <fieldset><legend>批量修改已勾选武将</legend>
        <label>属性 <select v-model="batch.attribute" @change="stageBatch"><option value="">不修改</option><option v-for="(name, n) in attributes" :key="n" :value="n">{{ name }}</option></select></label>
        <label>图鉴起始 ID <input v-model="batch.collection_start" type="number" min="0" max="2147483647" @input="stageBatch"></label>
        <p>填写后按勾选顺序递增分配图鉴 ID；冲突会整批拒绝。</p>
        <label>图鉴显示 <select v-model="batch.collection_visible" @change="stageBatch"><option value="">不修改</option><option value="true">显示</option><option value="false">隐藏</option></select></label>
        <label v-for="n in 2" :key="n">普通技能 {{ n }}
          <select v-model="batch[`skill_${n}`]" @change="stageBatch"><option value="">不修改</option>
            <option v-for="choice in choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">{{ choice.name }}（记录 {{ choice.id }}）</option>
          </select>
        </label>
        <label><input v-model="batch.confirmed" type="checkbox" @change="stageBatch"> 确认对已勾选武将应用以上字段</label>
      </fieldset>
      <form @submit.prevent><fieldset><legend>新增或修改星级定义</legend>
        <label>稀有度 ID <input v-model="star.id" type="number" min="0" max="2147483647" :disabled="starBusy || admin.queue.entries.has('star-editor')" @input="stageStar"></label>
        <label>星数 <input v-model="star.level" type="number" min="1" max="2147483647" @input="stageStar"></label>
        <label><input v-model="star.confirmed" type="checkbox" @change="stageStar"> 确认自动保存已有星级定义的修改</label>
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="starBusy" @click="createStar">新增星级定义</button>
        <ul><li v-for="row in stars" :key="row.rarity_id">
          稀有度 {{ row.rarity_id }}：{{ row.star_level }} 星
          <button class="btn btn-outline-danger btn-sm" type="button" :disabled="starBusy" @click="deleteStar(row)">删除</button>
        </li></ul>
        <p>存在玩家数据或抽卡历史时暂不支持删除；被武将或剧情角色引用的定义也不能删除。</p>
        <p>修改已有稀有度会影响所有使用该稀有度的武将；这些编号是本地定义。</p>
      </fieldset></form>
    </section>
    <CharacterEditor v-if="id !== null" :key="`${id}:${editorVersion}`" :id="id" @saved="saved" @choices="choices = $event"
      @created="created" @deleted="deleted" />
    <section v-else><h2>武将详情</h2><p>选择武将以编辑。</p></section>
  </div>
</template>
