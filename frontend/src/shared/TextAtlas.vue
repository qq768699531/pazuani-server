<script setup>
import { computed, inject, onMounted, ref, watch } from "vue";
import AtlasLayout from "./AtlasLayout.vue";
import AtlasHeader from "./AtlasHeader.vue";
import AtlasSearch from "./AtlasSearch.vue";
import Pagination from "./Pagination.vue";

const props = defineProps({
  title: String, unit: String, prefix: String, placeholder: String, empty: String,
  selection: [String, Number], busy: Boolean, entries: {type: Array, default: () => []}, loadPage: Function,
});
const emit = defineEmits(["select"]);
const admin = inject("admin");
const query = ref(""), applied = ref(""), page = ref(1), size = ref(20);
const loading = ref(false), result = ref({entries: [], total: 0});
const busy = computed(() => loading.value || props.busy);
const matches = computed(() => {
  const term = applied.value.toLowerCase();
  if (!term) return props.entries;
  return props.entries.filter(row => [row.id, row.name].join(" ").toLowerCase().includes(term));
});
const total = computed(() => props.loadPage ? result.value.total : matches.value.length);
const pages = computed(() => Math.max(1, Math.ceil(total.value / size.value)));
const rows = computed(() => props.loadPage ? result.value.entries :
  matches.value.slice((page.value - 1) * size.value, page.value * size.value));
watch(pages, count => { if (page.value > count) page.value = count; });

async function showPage(target, term = applied.value, pageSize = size.value) {
  if (props.loadPage) {
    if (loading.value) return;
    loading.value = true;
    try {
      result.value = await props.loadPage(target, term, pageSize);
      pageSize = result.value.page_size;
    } finally { loading.value = false; }
  }
  size.value = pageSize;
  page.value = target;
  applied.value = term;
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
      <div class="atlas-list" :class="prefix + '-list'" :aria-label="unit + '列表'">
        <button v-for="row in rows" :key="row.id" class="atlas-entry text-entry" type="button"
          :aria-pressed="selection === row.id" :disabled="busy" @click="emit('select', row.id)">
          <strong :title="row.name">{{ row.name }}</strong><small>{{ row.meta }}</small>
        </button>
        <p v-if="!rows.length && !busy" class="text-secondary text-center my-4">
          {{ applied ? "没有匹配记录" : empty }}
        </p>
      </div>
      <Pagination v-if="pages > 1" :prefix="prefix" :label="unit" :page="page" :pages="pages" :busy="busy" :load="showPage" />
    </template>
    <slot />
  </AtlasLayout>
</template>
