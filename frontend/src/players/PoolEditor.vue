<script setup>
import { computed, inject, onMounted, onBeforeUnmount, ref } from "vue";
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import GachaConfig from "./GachaConfig.vue";
import { api } from "./api.js";

const admin = inject("admin");
const pools = ref([]), characters = ref([]), active = ref(-1), current = ref(0);
const loaded = ref(false), busy = ref(false), search = ref(""), star = ref("");
const original = ref(""), revision = ref(0), message = ref("");
const pool = computed(() => pools.value[current.value]);
const catalog = computed(() => new Map(characters.value.map(c => [c.id, c])));
const members = computed(() => new Set(pool.value?.entries.map(e => e.id)));
const stars = computed(() => [...new Set(characters.value.map(c => c.star))].sort((a,b) => b-a));
const matches = computed(() => characters.value.filter(c => !members.value.has(c.id)
  && (star.value === "" || c.star === star.value)
  && (c.id + " " + c.name).toLowerCase().includes(search.value.trim().toLowerCase())));
const total = computed(() => pool.value?.entries.reduce((sum, e) =>
  sum + (catalog.value.has(e.id) ? Number(e.weight) : 0), 0) || 0);
const snapshot = () => JSON.stringify([active.value, pools.value]);
const dirty = computed(() => loaded.value && snapshot() !== original.value);
function protect(event) {
  if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = ""; }
}
function accept(data) {
  pools.value = data.pools;
  revision.value = data.revision;
  active.value = data.pools.findIndex(p => p.name === data.active);
  current.value = Math.max(0, Math.min(current.value, data.pools.length - 1));
  original.value = snapshot();
  loaded.value = true;
}
async function load() {
  if (dirty.value && !confirm("放弃未保存的卡池修改并重新读取？")) return;
  busy.value = true;
  try {
    const data = await admin.request(api.pools);
    characters.value = data.characters;
    accept(data);
    current.value = Math.max(0, active.value);
    message.value = "";
  } catch (error) { message.value = error.message; }
  finally { busy.value = false; }
}
onMounted(() => { window.addEventListener("beforeunload", protect); load(); });
onBeforeUnmount(() => window.removeEventListener("beforeunload", protect));
function create() {
  pools.value.push({name: "", entries: []});
  current.value = pools.value.length - 1;
}
function remove() {
  if (!confirm("删除此方案？删除生效方案后将恢复默认均等抽取，保存后生效。")) return;
  if (active.value === current.value) active.value = -1;
  else if (active.value > current.value) active.value--;
  pools.value.splice(current.value, 1);
  current.value = Math.max(0, current.value - 1);
}
function add(rows) {
  pool.value.entries.push(...rows.map(c => ({id: c.id, weight: 1})));
}
async function save() {
  for (const [i, p] of pools.value.entries()) {
    if (!p.name.trim() || !p.entries.length || p.entries.some(e => !catalog.value.has(e.id)
      || !Number.isInteger(e.weight) || e.weight < 1 || e.weight > 1000000)) {
      current.value = i;
      message.value = "请填写名称，至少添加一名可用武将，移除失效条目并检查权重。";
      return;
    }
  }
  if (new Set(pools.value.map(p => p.name)).size !== pools.value.length) {
    message.value = "方案名称不能重复";
    return;
  }
  busy.value = true;
  try {
    accept(await admin.post(api.pools, {active: pools.value[active.value]?.name ?? null,
      pools: pools.value, expected: revision.value}));
    message.value = "";
    admin.status.value = "卡池已保存，后续好友抽取使用新设置";
  } catch (error) { message.value = error.message; }
  finally { busy.value = false; }
}
</script>
<template>
  <AtlasLayout label="好友卡池" :busy="busy" :selection="current">
    <template #list>
      <AtlasHeader title="好友卡池" unit="方案" :total="pools.length" add="新建方案"
        :disabled="busy || !loaded || pools.length >= 32" @create="create" />
      <label>保存后生效的方案
        <select class="form-select" v-model="active" :disabled="busy || !loaded">
          <option :value="-1">默认 · 全部可用武将均等抽取</option>
          <option v-for="(p,i) in pools" :key="i" :value="i">{{ p.name || '未命名方案' }}</option>
        </select>
      </label>
      <div class="atlas-list" aria-label="编辑方案">
        <button v-for="(p,i) in pools" :key="i" class="atlas-entry text-entry" :aria-pressed="current === i"
          :disabled="busy" @click="current = i">
          <strong class="text-break">{{ p.name || '未命名方案' }}</strong>
          <small>{{ p.entries.length }} 人{{ i === active ? ' · 已选用' : '' }}</small>
        </button>
      </div>
    </template>
    <section aria-label="卡池详情">
      <div class="d-flex flex-wrap gap-2 align-items-center">
        <button class="btn btn-primary" :disabled="busy || !dirty" @click="save">保存全部方案</button>
        <button class="btn btn-outline-secondary" :disabled="busy" @click="load">重新读取</button>
        <span v-if="busy">处理中…</span>
        <span v-else-if="loaded" :class="dirty ? 'text-warning-emphasis' : 'text-success'">
          {{ dirty ? '有未保存的修改' : '当前生效 · ' + (pools[active]?.name ?? '默认均等抽取') }}
        </span>
      </div>
      <p v-if="message" class="alert alert-danger mt-2" role="alert">{{ message }}</p>
      <fieldset v-if="loaded && pool" :disabled="busy">
        <div class="d-flex gap-3 flex-wrap align-items-end mb-3">
          <label class="mb-0">方案名称<input v-model.trim="pool.name" maxlength="50"></label>
          <button class="btn btn-outline-danger" @click="remove">删除方案</button>
        </div>
        <div class="row g-4">
          <div class="col-lg-5">
            <h3>可添加武将 · {{ matches.length }}</h3>
            <div class="d-flex gap-2">
              <label class="flex-grow-1">搜索<input v-model="search" type="search" placeholder="武将名或 ID"></label>
              <label>星级<select v-model="star"><option value="">全部</option>
                <option v-for="s in stars" :key="s" :value="s">{{ s }} 星</option>
              </select></label>
            </div>
            <button class="btn btn-sm btn-outline-primary" :disabled="!matches.length" @click="add(matches)">添加全部匹配项</button>
            <ul class="scroll mt-2"><li v-for="c in matches" :key="c.id">
              <button class="btn btn-light btn-sm" @click="add([c])">＋ {{ c.star }}★ · {{ c.name }} #{{ c.id }}</button>
            </li></ul>
          </div>
          <div class="col-lg-7">
            <h3>方案名单 · {{ pool.entries.length }} 人 · 总权重 {{ total }}</h3>
            <p v-if="!pool.entries.length">从可添加武将中选择成员，初始权重为 1。</p>
            <div v-else class="scroll">
              <table class="table align-middle">
                <thead class="sticky-top"><tr><th>武将</th><th>权重</th><th>单次概率</th><th>操作</th></tr></thead>
                <tbody><tr v-for="(e,i) in pool.entries" :key="e.id">
                  <td :class="{'text-danger': !catalog.has(e.id)}">{{ catalog.get(e.id)?.name ?? '已失效' }} #{{ e.id }}</td>
                  <td><input v-model.number="e.weight" class="form-control" type="number" min="1" max="1000000"
                    :aria-label="'权重 ' + e.id"></td>
                  <td>{{ total && catalog.has(e.id) && e.weight > 0 ? (100 * e.weight / total).toFixed(4) + '%' : '—' }}</td>
                  <td><button class="btn btn-sm btn-outline-danger" @click="pool.entries.splice(i,1)">移除</button></td>
                </tr></tbody>
              </table>
            </div>
          </div>
        </div>
      </fieldset>
      <p v-else-if="loaded" class="text-body-secondary text-center my-4">新建方案后可添加武将和设置权重</p>
      <GachaConfig />
    </section>
  </AtlasLayout>
</template>
<style scoped>
.scroll { max-height: 48vh; overflow: auto; }
td input { width: 8rem; }
</style>
