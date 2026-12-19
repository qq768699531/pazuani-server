<script setup>
import { computed, inject, onMounted, onBeforeUnmount, ref, watch } from "vue";
import GachaConfig from "./GachaConfig.vue";
import Pagination from "../shared/Pagination.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import { api } from "./api.js";

const {type} = defineProps({type: {type: Object, required: true}});
const admin = inject("admin");
const weighted = type.weighted;
const settings = ref(null);
const pools = ref([]), characters = ref([]), active = ref(-1), current = ref(0);
const loaded = ref(false), busy = ref(false), search = ref(""), star = ref("");
const original = ref(""), revision = ref(0), message = ref("");
const pool = computed(() => pools.value[current.value]);
const room = computed(() => type.limit ? type.limit - (pool.value?.entries.length || 0) : Infinity);
const catalog = computed(() => new Map(characters.value.map(c => [c.id, c])));
const members = computed(() => new Set(pool.value?.entries.map(e => e.id)));
const stars = computed(() => [...new Set(characters.value.map(c => c.star))].sort((a,b) => b-a));
const matches = computed(() => characters.value.filter(c => !members.value.has(c.id)
  && (star.value === "" || c.star === star.value)
  && (c.id + " " + c.name).toLowerCase().includes(search.value.trim().toLowerCase())));
const pageSize = 50;
const candidatePage = ref(1), memberPage = ref(1);
const pages = count => Math.max(1, Math.ceil(count / pageSize));
const slice = (rows, page) => rows.slice((page - 1) * pageSize, page * pageSize);
watch([search, star, pool], () => { candidatePage.value = 1; });
watch(pool, () => { memberPage.value = 1; });
watch(() => matches.value.length, n => { candidatePage.value = Math.min(candidatePage.value, pages(n)); });
watch(() => pool.value?.entries.length || 0, n => { memberPage.value = Math.min(memberPage.value, pages(n)); });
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
    const data = await admin.request(type.id === "friend" ? api.pools : `${api.pools}?kind=${type.id}`);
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
  if (!confirm("删除此方案？删除选用方案后，保存时将自动关闭此卡池。")) return;
  if (active.value === current.value) active.value = -1;
  else if (active.value > current.value) active.value--;
  pools.value.splice(current.value, 1);
  current.value = Math.max(0, current.value - 1);
}
function add(rows) {
  if (rows.length > room.value) return;
  pool.value.entries.push(...rows.map(c => ({id: c.id, weight: 1})));
}
async function save() {
  for (const [i, p] of pools.value.entries()) {
    if (!p.name.trim() || p.entries.some(e => !catalog.value.has(e.id)
      || !Number.isInteger(e.weight) || e.weight < 1 || e.weight > 1000000)) {
      current.value = i;
      message.value = "请填写名称，移除失效条目并检查权重。";
      return;
    }
  }
  if (new Set(pools.value.map(p => p.name)).size !== pools.value.length) {
    message.value = "方案名称不能重复";
    return;
  }
  busy.value = true;
  try {
    const selected = pool.value?.name;
    accept(await admin.post(api.pools, {...(type.id === "friend" ? {} : {kind: type.id}),
      active: pools.value[active.value]?.name ?? null,
      pools: pools.value, expected: revision.value}));
    message.value = "";
    current.value = Math.max(0, pools.value.findIndex(p => p.name === selected));
    await settings.value?.load?.();
    admin.status.value = type.name + "已保存";
  } catch (error) { message.value = error.message; }
  finally { busy.value = false; }
}
</script>
<template>
  <section aria-label="卡池详情">
    <AtlasHeader :title="type.name" unit="方案" :total="pools.length" add="新建方案"
      :disabled="busy || !loaded || pools.length >= 32" @create="create" />
    <p class="text-body-secondary small">{{ type.rule }}</p>
    <fieldset :disabled="busy"><GachaConfig ref="settings" :kind="type.id" /></fieldset>
    <label>保存后选用的方案
      <select class="form-select" v-model="active" :disabled="busy || !loaded">
        <option :value="-1">不选用方案（关闭卡池）</option>
        <option v-for="(p,i) in pools" :key="i" :value="i">{{ p.name || '未命名方案' }}</option>
      </select>
    </label>
    <div class="d-flex flex-wrap gap-2 align-items-center">
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="admin.queue?.pending() ? admin.navigate(save) : save()">保存全部方案</button>
      <button class="btn btn-outline-secondary" :disabled="busy" @click="load">重新读取</button>
      <span v-if="busy">处理中…</span>
      <span v-else-if="loaded" :class="dirty ? 'text-warning-emphasis' : 'text-success'">
        {{ dirty ? '有未保存的修改' : active < 0 ? '未选用方案' : '当前选用 · ' + pools[active].name }}
      </span>
    </div>
    <p v-if="message" class="alert alert-danger mt-2" role="alert">{{ message }}</p>
    <nav v-if="pools.length" class="nav nav-tabs mt-3" aria-label="编辑方案">
      <button v-for="(p,i) in pools" :key="i" class="nav-link text-break" :class="{active:current === i}"
        :aria-pressed="current === i" :disabled="busy" @click="current = i">
        {{ p.name || '未命名方案' }} · {{ p.entries.length }} 人{{ i === active ? ' · 已选用' : '' }}
      </button>
    </nav>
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
          <button class="btn btn-sm btn-outline-primary" :disabled="!matches.length || matches.length > room" @click="add(matches)">添加全部匹配项</button>
          <ul :key="candidatePage" class="scroll mt-2"><li v-for="c in slice(matches, candidatePage)" :key="c.id">
            <button class="btn btn-light btn-sm" :disabled="room <= 0" @click="add([c])">＋ {{ c.star }}★ · {{ c.name }} #{{ c.id }}</button>
          </li></ul>
          <Pagination v-if="matches.length > pageSize" :prefix="type.id + '-candidates'" label="候选武将"
            :page="candidatePage" :pages="pages(matches.length)" :load="value => candidatePage = value" />
        </div>
        <div class="col-lg-7">
          <h3>方案名单 · {{ pool.entries.length }} 人<span v-if="weighted"> · 总权重 {{ total }}</span></h3>
          <p v-if="!pool.entries.length">请选择要添加的武将。</p>
          <div v-else :key="memberPage" class="scroll">
            <table class="table align-middle">
              <thead class="sticky-top"><tr><th>武将</th><template v-if="weighted"><th>权重</th><th>{{ type.id.startsWith("stepup") ? "非保底概率" : "单次概率" }}</th></template><th>操作</th></tr></thead>
              <tbody><tr v-for="(e,i) in slice(pool.entries, memberPage)" :key="e.id">
                <td :class="{'text-danger': !catalog.has(e.id)}">{{ catalog.get(e.id)?.name ?? '已失效' }} #{{ e.id }}</td>
                <td v-if="weighted"><input v-model.number="e.weight" class="form-control" type="number" min="1" max="1000000"
                  :aria-label="'权重 ' + e.id"></td>
                <td v-if="weighted">{{ total && catalog.has(e.id) && e.weight > 0 ? (100 * e.weight / total).toFixed(4) + '%' : '—' }}</td>
                <td><button class="btn btn-sm btn-outline-danger" @click="pool.entries.splice((memberPage - 1) * pageSize + i, 1)">移除</button></td>
              </tr></tbody>
            </table>
          </div>
          <Pagination v-if="pool.entries.length > pageSize" :prefix="type.id + '-members'" label="方案成员"
            :page="memberPage" :pages="pages(pool.entries.length)" :load="value => memberPage = value" />
        </div>
      </div>
    </fieldset>
    <p v-else-if="loaded" class="text-body-secondary text-center my-4">新建方案后可添加武将</p>
  </section>
</template>
<style scoped>
.scroll { max-height: 48vh; overflow: auto; }
td input { width: 8rem; }
</style>
