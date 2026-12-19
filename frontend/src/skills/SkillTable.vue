<script setup>
import { computed, inject, nextTick, reactive, ref, watch } from "vue";
import SkillRecord from "./SkillRecord.vue";
import SkillEffect from "./SkillEffect.vue";

const props = defineProps({
  records: Array, effects: Array, missing: Array, names: Array, examples: Object, symbols: Object, busy: Boolean,
});
const emit = defineEmits(["add", "delete", "effectSaved"]);
const admin = inject("admin");
const pageSize = 10;
const tabs = {records: "技能列表", effects: "共享效果定义"};
const tab = ref("records");
const pages = reactive({records: 1, effects: 1});
const searches = reactive({records: "", effects: ""});
const search = ref(""), jump = ref(1), scroller = ref(null);
const effectIds = computed(() => {
  const ids = new Map();
  for (const effect of props.effects)
    for (const id of effect.references) ids.set(id, effect.id);
  return ids;
});
const byId = computed(() => new Map(props.records.map(row => [row.id, row])));
const results = computed(() => {
  const term = searches[tab.value].trim().toLowerCase();
  if (!term) return props[tab.value];
  const matches = row => {
    if (!row) return false;
    const index = row.param.em_cnattypeid - 1;
    return [row.id, row.name, row.description, props.names[index], props.examples[index], props.symbols[index]]
      .join(" ").toLowerCase().includes(term);
  };
  if (tab.value === "records") return props.records.filter(matches);
  return props.effects.filter(effect => String(effect.id).includes(term)
    || effect.references.some(id => matches(byId.value.get(id))));
});
const total = computed(() => Math.max(1, Math.ceil(results.value.length / pageSize)));
const page = computed(() => Math.min(pages[tab.value], total.value));
const rows = computed(() => results.value.slice((page.value - 1) * pageSize, page.value * pageSize));

watch([tab, page, total], () => {
  pages[tab.value] = page.value;
  jump.value = page.value;
  if (scroller.value) scroller.value.scrollTop = 0;
});
function select(next) {
  admin.navigate(() => {
    tab.value = next;
    search.value = searches[next];
  });
}
function filter(value) {
  search.value = value;
  admin.navigate(() => {
    searches[tab.value] = value;
    pages[tab.value] = 1;
    scroller.value.scrollTop = 0;
  });
}
function go(number) {
  if (!Number.isInteger(number) || number < 1 || number > total.value) {
    jump.value = page.value;
    return;
  }
  admin.navigate(() => { pages[tab.value] = number; });
}
function openEffect(id) {
  admin.navigate(() => {
    tab.value = "effects";
    search.value = searches.effects = "";
    const index = props.effects.findIndex(effect => effect.id === id);
    pages.effects = Math.floor(index / pageSize) + 1;
    nextTick(() => {
      const details = scroller.value?.querySelectorAll("details")[index % pageSize];
      if (details) {
        details.open = true;
        details.scrollIntoView?.({block: "nearest"});
      }
    });
  });
}
</script>

<template>
  <section class="skill-table">
    <div class="nav nav-tabs" aria-label="普通技能管理">
      <button v-for="(title, key) in tabs" :key="key" class="nav-link" type="button"
        :class="{active: tab === key}" :aria-pressed="tab === key" :disabled="busy" @click="select(key)">
        {{ title }}
      </button>
    </div>
    <div class="d-flex align-items-center gap-3 flex-wrap">
      <input type="search" class="form-control form-control-sm" :value="search" :disabled="busy"
        :aria-label="'查找' + tabs[tab]" @input="filter($event.target.value)"
        :placeholder="tab === 'records' ? '技能 ID、名称、说明或枚举名' : '效果 ID、关联技能 ID 或名称'">
      <span class="small text-body-secondary">共 {{ results.length }} 条</span>
      <button v-if="tab === 'records' && missing.length" type="button" class="btn btn-sm btn-outline-primary ms-auto"
        :disabled="busy" @click="emit('add')">补齐 {{ missing.length }} 种缺失技能</button>
    </div>
    <div ref="scroller" class="table-responsive">
      <table v-if="tab === 'records'" class="table table-hover align-middle" aria-label="技能列表">
        <thead><tr><th>ID</th><th>类型 / 网络值</th><th>名称</th><th>说明</th><th>效果 ID</th><th>操作</th></tr></thead>
        <tbody>
          <SkillRecord v-for="row in rows" :key="row.id" :record="row" :type-name="names[row.param.em_cnattypeid - 1]"
            :symbol="symbols[row.param.em_cnattypeid - 1]" :example="examples[row.param.em_cnattypeid - 1]"
            :effect-id="effectIds.get(row.id)" :disabled="busy" @effect="openEffect"
            @saved="row.revision = $event" @delete="emit('delete', row)" />
        </tbody>
      </table>
      <table v-else class="table align-middle" aria-label="共享效果定义">
        <thead><tr><th>效果定义</th><th>网络值</th><th>关联技能 ID</th></tr></thead>
        <tbody>
          <tr v-for="effect in rows" :key="effect.id">
            <td><SkillEffect :effect="effect" :disabled="busy"
              @saved="(item, result) => emit('effectSaved', item, result)" /></td>
            <td>{{ effect.values.em_cnattypeid }}</td>
            <td>{{ effect.references.join('、') || '无' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!rows.length" class="text-center text-body-secondary py-4">没有匹配记录</p>
    </div>
    <div class="paging mt-0">
      <button type="button" class="btn btn-sm btn-outline-secondary" :disabled="busy || page <= 1" @click="go(page - 1)">上一页</button>
      <span aria-live="polite">第 {{ page }} / {{ total }} 页</span>
      <button type="button" class="btn btn-sm btn-outline-secondary" :disabled="busy || page >= total" @click="go(page + 1)">下一页</button>
      <form class="page-jump" aria-label="跳转页码" @submit.prevent="go(jump)">
        <input v-model.number="jump" class="form-control form-control-sm" aria-label="页码" type="number"
          min="1" :max="total" required :disabled="busy">
        <button class="btn btn-sm btn-outline-primary" :disabled="busy">跳转</button>
      </form>
    </div>
  </section>
</template>

<style scoped>
.skill-table { display: grid; grid-template-rows: auto auto minmax(0, 1fr) auto; gap: 1rem; }
input[type=search] { max-width: 24rem; }
.page-jump input { width: 5rem; }
table { min-width: 50rem; margin: 0; }
thead { position: sticky; top: 0; z-index: 1; --bs-table-bg: var(--bs-tertiary-bg); }
th { white-space: nowrap; font-size: .875rem; }
table[aria-label="技能列表"] th:nth-child(3) { width: 24%; }
table[aria-label="技能列表"] th:nth-child(4) { width: 38%; }
table[aria-label="共享效果定义"] th:first-child { width: 65%; }
td { overflow-wrap: anywhere; vertical-align: top; }
:deep(details[open]) { display: grid; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); gap: .5rem; }
:deep(details > summary), :deep(details > p) { grid-column: 1 / -1; }
:deep(details > label) { margin: 0; font-size: .85rem; }
@media (max-width: 991px), (max-height: 719px) {
  .skill-table { grid-template-rows: auto; }
  .table-responsive { max-height: 65vh; }
}
</style>
