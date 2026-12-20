<script setup>
import StateIcon from "../shared/StateIcon.vue";
import ResourceCard from "../shared/ResourceCard.vue";
import { computed, inject, onMounted, onBeforeUnmount, ref, watch } from "vue";
import GachaConfig from "./GachaConfig.vue";
import Pagination from "../shared/Pagination.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import { api } from "./api.js";

const {type} = defineProps({type: {type: Object, required: true}});
const emit = defineEmits(["configured", "busy", "cleared"]);
const admin = inject("admin");
const weighted = type.weighted;
const settings = ref(null), toggleTarget = ref(null);
const entries = ref([]), characters = ref([]);
const query = ref(""), candidate = ref(null);
const members = computed(() => new Set(entries.value.map(e => e.id)));
const candidates = computed(() => {
  const term = query.value.trim().toLowerCase();
  return characters.value.filter(c => !members.value.has(c.id)
    && (!term || String(c.id) === term || c.name.toLowerCase().includes(term)));
});
watch(query, () => { candidate.value = null; });
function add() {
  if (candidate.value == null || members.value.has(candidate.value)) return;
  entries.value.push({id: candidate.value, weight: 1});
  memberPage.value = pages(entries.value.length);
  candidate.value = null;
}
const loaded = ref(false), busy = ref(false);
watch(busy, value => emit("busy", type.roster, value));
const original = ref(""), revision = ref(0), message = ref("");
const catalog = computed(() => new Map(characters.value.map(c => [c.id, c])));
const pageSize = 50;
const memberPage = ref(1);
const pages = count => Math.max(1, Math.ceil(count / pageSize));
const slice = (rows, page) => rows.slice((page - 1) * pageSize, page * pageSize);
watch(() => entries.value.length, n => { memberPage.value = Math.min(memberPage.value, pages(n)); });
const total = computed(() => entries.value.reduce((sum, e) =>
  sum + (catalog.value.has(e.id) ? Number(e.weight) : 0), 0) || 0);
const snapshot = () => JSON.stringify(entries.value);
const dirty = computed(() => loaded.value && snapshot() !== original.value);
function protect(event) {
  if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = ""; }
}
function accept(data) {
  entries.value = data.entries;
  revision.value = data.revision;
  original.value = snapshot();
  loaded.value = true;
}
async function load() {
  busy.value = true;
  try {
    const data = await admin.request(type.id === "friend" ? api.pools : `${api.pools}?kind=${type.id}`);
    characters.value = data.characters;
    accept(data);
    message.value = "";
  } catch (error) { message.value = error.message; }
  finally { busy.value = false; }
}
onMounted(() => { window.addEventListener("beforeunload", protect); load(); });
onBeforeUnmount(() => window.removeEventListener("beforeunload", protect));
async function save() {
  if (entries.value.some(e => !catalog.value.has(e.id)
      || !Number.isInteger(e.weight) || e.weight < 1 || e.weight > 1000000)) {
    message.value = "请移除失效成员，并将权重设为 1 到 1000000 的整数。";
    return;
  }
  busy.value = true;
  try {
    accept(await admin.post(api.pools, {kind: type.id, entries: entries.value, revision: revision.value}));
    message.value = "";
    if (!entries.value.length) emit("cleared", type.roster);
    await settings.value?.load?.();
    admin.status.value = type.name + "已保存";
  } catch (error) { message.value = error.message; }
  finally { busy.value = false; }
}
</script>
<template>
  <section aria-label="卡池详情">
    <AtlasHeader :title="type.name" unit="成员" :total="entries.length">
      <span ref="toggleTarget" class="d-inline-flex"></span>
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="admin.queue?.pending() ? admin.navigate(save) : save()">保存名单</button>
    </AtlasHeader>
    <p class="text-body-secondary small">{{ type.rule }}</p>
    <GachaConfig :key="type.id" ref="settings" :kind="type.id" :disabled="busy"
      :toggle-target="toggleTarget" @configured="(id, data) => emit('configured', id, data)" />
    <p v-if="message" class="alert alert-danger mt-2" role="alert">{{ message }}</p>
    <p v-if="busy" role="status"><StateIcon label="处理中…" icon="busy" /></p>
    <p v-else-if="dirty" class="small text-warning-emphasis" role="status"><StateIcon label="名单有未保存的修改" icon="edit" /></p>
    <fieldset v-if="loaded" :disabled="busy">
      <legend class="h6">卡池名单<span v-if="weighted"> · 总权重 {{ total }}</span></legend>
      <div class="d-flex gap-2 flex-wrap align-items-center mb-2">
        <input v-model="query" type="search" class="form-control w-auto" placeholder="武将名称或 ID" aria-label="搜索可添加武将">
        <select v-model="candidate" class="form-select w-auto" aria-label="待添加武将">
          <option :value="null">{{ candidates.length ? '选择武将' : '无可添加武将' }}</option>
          <option v-for="c in candidates.slice(0, 100)" :key="c.id" :value="c.id">#{{ c.id }} · {{ c.name }} · ★{{ c.star }}</option>
        </select>
        <button type="button" class="btn btn-outline-primary" :disabled="candidate == null" @click="add">添加成员</button>
        <small v-if="candidates.length > 100">显示前 100 人，可搜索其余武将。</small>
      </div>
      <p v-if="!entries.length">名单为空，保存后将关闭卡池。</p>
      <div v-else :key="memberPage" class="scroll">
        <table class="table align-middle">
          <thead class="sticky-top"><tr><th>武将</th><template v-if="weighted"><th>权重</th><th>{{ type.id.startsWith("stepup") ? "非保底概率" : "单次概率" }}</th></template><th>操作</th></tr></thead>
          <tbody><tr v-for="e in slice(entries, memberPage)" :key="e.id">
            <td :class="{'text-danger': !catalog.has(e.id)}"><ResourceCard kind="character" :entry="catalog.get(e.id) || {id: e.id, name: '已失效', image: ''}" /></td>
            <td v-if="weighted"><input v-model.number="e.weight" class="form-control" type="number" min="1" max="1000000"
              :aria-label="'权重 ' + e.id"></td>
            <td v-if="weighted">{{ total && catalog.has(e.id) && e.weight > 0 ? (100 * e.weight / total).toFixed(4) + '%' : '—' }}</td>
            <td><button type="button" class="btn btn-sm btn-outline-danger" :aria-label="'移除 ' + e.id"
              @click="entries.splice(entries.indexOf(e), 1)">移除</button></td>
          </tr></tbody>
        </table>
      </div>
      <Pagination v-if="entries.length > pageSize" :prefix="type.id + '-members'" label="卡池成员"
        :page="memberPage" :pages="pages(entries.length)" :load="value => memberPage = value" />
    </fieldset>
  </section>
</template>
<style scoped>
.scroll { max-height: 48vh; overflow: auto; }
td input { width: 8rem; }
</style>
