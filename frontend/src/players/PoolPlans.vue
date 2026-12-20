<script setup>
import ResourceCard from "../shared/ResourceCard.vue";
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
const loaded = ref(false), busy = ref(false);
const original = ref(""), revision = ref(0), message = ref("");
const pool = computed(() => pools.value[current.value]);
const catalog = computed(() => new Map(characters.value.map(c => [c.id, c])));
const pageSize = 50;
const memberPage = ref(1);
const pages = count => Math.max(1, Math.ceil(count / pageSize));
const slice = (rows, page) => rows.slice((page - 1) * pageSize, page * pageSize);
watch(pool, () => { memberPage.value = 1; });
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
async function save() {
  for (const [i, p] of pools.value.entries()) {
    if (!p.name.trim() || p.entries.some(e => !catalog.value.has(e.id)
      || !Number.isInteger(e.weight) || e.weight < 1 || e.weight > 1000000)) {
      current.value = i;
      message.value = "请检查名称和权重。失效成员需另行维护。";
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
    <AtlasHeader :title="type.name" unit="方案" :total="pools.length">
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="admin.queue?.pending() ? admin.navigate(save) : save()">保存全部方案</button>
    </AtlasHeader>
    <p class="text-body-secondary small">{{ type.rule }}</p>
    <GachaConfig ref="settings" :kind="type.id" :disabled="busy" />
    <label>保存后选用的方案
      <select class="form-select" v-model="active" :disabled="busy || !loaded">
        <option :value="-1">不选用方案（关闭卡池）</option>
        <option v-for="(p,i) in pools" :key="i" :value="i">{{ p.name || '未命名方案' }}</option>
      </select>
    </label>
    <div class="small">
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
      <label>方案名称<input v-model.trim="pool.name" maxlength="50"></label>
      <h3>方案名单 · {{ pool.entries.length }} 人<span v-if="weighted"> · 总权重 {{ total }}</span></h3>
      <p v-if="!pool.entries.length">暂无成员。</p>
      <div v-else :key="memberPage" class="scroll">
        <table class="table align-middle">
          <thead class="sticky-top"><tr><th>武将</th><template v-if="weighted"><th>权重</th><th>{{ type.id.startsWith("stepup") ? "非保底概率" : "单次概率" }}</th></template></tr></thead>
          <tbody><tr v-for="e in slice(pool.entries, memberPage)" :key="e.id">
            <td :class="{'text-danger': !catalog.has(e.id)}"><ResourceCard kind="character" :entry="catalog.get(e.id) || {id: e.id, name: '已失效', image: ''}" /></td>
            <td v-if="weighted"><input v-model.number="e.weight" class="form-control" type="number" min="1" max="1000000"
              :aria-label="'权重 ' + e.id"></td>
            <td v-if="weighted">{{ total && catalog.has(e.id) && e.weight > 0 ? (100 * e.weight / total).toFixed(4) + '%' : '—' }}</td>
          </tr></tbody>
        </table>
      </div>
      <Pagination v-if="pool.entries.length > pageSize" :prefix="type.id + '-members'" label="方案成员"
        :page="memberPage" :pages="pages(pool.entries.length)" :load="value => memberPage = value" />
    </fieldset>
    <p v-else-if="loaded" class="text-body-secondary text-center my-4">暂无方案</p>
  </section>
</template>
<style scoped>
.scroll { max-height: 48vh; overflow: auto; }
td input { width: 8rem; }
</style>
