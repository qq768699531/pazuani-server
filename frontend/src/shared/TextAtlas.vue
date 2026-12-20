<script setup>
import AtlasOptions from "./AtlasOptions.vue";
import { computed, inject, onMounted, ref, watch } from "vue";
import { arrange } from "./atlasOptions.js";
import AtlasLayout from "./AtlasLayout.vue";
import AtlasHeader from "./AtlasHeader.vue";
import AtlasSearch from "./AtlasSearch.vue";
import Pagination from "./Pagination.vue";

const props = defineProps({
  fields: Object, title: String, unit: String, prefix: String, placeholder: String, empty: String,
  selection: [String, Number], busy: Boolean, entries: {type: Array, default: () => []}, loadPage: Function,
});
const emit = defineEmits(["select"]);
const admin = inject("admin");
const query = ref(""), applied = ref(""), page = ref(1), size = ref(20);
const loading = ref(false), result = ref({entries: [], total: 0});
const busy = computed(() => loading.value || props.busy);
const options = ref({});
const matches = computed(() => {
  const term = applied.value.toLowerCase();
  const found = props.entries.filter(row => !term || [row.id, row.name].join(" ").toLowerCase().includes(term));
  return arrange(found, props.fields, options.value);
});
const total = computed(() => props.loadPage ? result.value.total : matches.value.length);
const pages = computed(() => Math.max(1, Math.ceil(total.value / size.value)));
const rows = computed(() => props.loadPage ? result.value.entries :
  matches.value.slice((page.value - 1) * size.value, page.value * size.value));
watch(pages, count => { if (page.value > count) page.value = count; });

async function showPage(target, term = applied.value, pageSize = size.value, next = options.value) {
  if (props.loadPage) {
    if (loading.value) return;
    loading.value = true;
    try {
      result.value = await props.loadPage(target, term, pageSize, next);
      pageSize = result.value.page_size;
    } finally { loading.value = false; }
  }
  size.value = pageSize;
  page.value = target;
  applied.value = term;
  options.value = next;
}
function apply(next) {
  const update = () => showPage(1, applied.value, size.value, next);
  if (props.loadPage) admin.navigate(update);
  else update();
}
function search(term) {
  if (props.loadPage) admin.navigate(() => showPage(1, term.trim()));
  else showPage(1, term.trim());
}
function resizePage(pageSize, target) {
  showPage(target, applied.value, pageSize).catch(error => { admin.status.value = error.message; });
}
onMounted(() => {
  if (props.loadPage) resizePage(50, 1);
});
</script>

<template>
  <AtlasLayout :label="title" :busy="busy" :selection="selection" :page="page" :page-size="size" @resize-page="resizePage">
    <template #list>
      <AtlasHeader :title="title" :unit="unit" :total="total">
        <template v-if="$slots.actions" #default><slot name="actions" /></template>
      </AtlasHeader>
      <AtlasSearch v-model="query" :live="!loadPage" :applied="applied" :busy="busy"
        :label="'查找' + unit" :placeholder="placeholder" @search="search" />
      <AtlasOptions :fields="fields" :options="options" :busy="busy" @apply="apply" />
      <div class="atlas-list" :class="prefix + '-list'" :aria-label="unit + '列表'">
        <button v-for="row in rows" :key="row.id" class="atlas-entry text-entry" type="button"
          :aria-pressed="selection === row.id" :disabled="busy" @click="emit('select', row.id)">
          <strong :title="row.name">{{ row.name }}</strong><small>{{ row.meta }}</small>
        </button>
        <p v-if="!rows.length && !busy" class="text-secondary text-center my-4">
          {{ applied || Object.keys(options).length ? "没有匹配记录" : empty }}
        </p>
      </div>
      <Pagination v-if="pages > 1" :prefix="prefix" :label="unit" :page="page" :pages="pages" :busy="busy" :load="showPage" />
    </template>
    <slot />
  </AtlasLayout>
</template>
