<script setup>
import StateIcon from "./StateIcon.vue";
import ResourceCard from "./ResourceCard.vue";
import AtlasOptions from "./AtlasOptions.vue";
import AtlasFilters from "./AtlasFilters.vue";
import { computed, inject, onMounted, ref, watch } from "vue";
import { arrange } from "./atlasOptions.js";
import AtlasLayout from "./AtlasLayout.vue";
import AtlasHeader from "./AtlasHeader.vue";
import Pagination from "./Pagination.vue";

const props = defineProps({
  cardKind: String, fields: Object, title: String, unit: String, prefix: String, placeholder: String, empty: String,
  selection: [String, Number], autoSelect: Boolean, busy: Boolean, entries: {type: Array, default: () => []}, loadPage: Function,
});
const emit = defineEmits(["select"]);
const admin = inject("admin");
const page = ref(1), size = ref(20);
const loading = ref(false), result = ref({entries: [], total: 0});
const busy = computed(() => loading.value || props.busy);
const options = ref({});
const columns = computed(() => Object.fromEntries(Object.entries(props.fields).filter(([, field]) => !field.filterOnly)));
const matches = computed(() => {
  const term = (options.value.search || "").toLowerCase();
  const found = props.entries.filter(row => !term || [row.id, row.name, row.searchText].join(" ").toLowerCase().includes(term));
  return arrange(found, props.fields, options.value);
});
const total = computed(() => props.loadPage ? result.value.total : matches.value.length);
const pages = computed(() => Math.max(1, Math.ceil(total.value / size.value)));
const rows = computed(() => props.loadPage ? result.value.entries :
  matches.value.slice((page.value - 1) * size.value, page.value * size.value));
watch(rows, visible => {
  if (props.autoSelect && !visible.some(row => row.id === props.selection))
    emit("select", visible[0]?.id);
}, {immediate: true});
watch(pages, count => { if (page.value > count) page.value = count; });

async function showPage(target, pageSize = size.value, next = options.value) {
  if (props.loadPage) {
    if (loading.value) return;
    loading.value = true;
    try {
      result.value = await props.loadPage(target, next.search || "", pageSize, next);
      pageSize = result.value.page_size;
    } finally { loading.value = false; }
  }
  size.value = pageSize;
  page.value = target;
  options.value = next;
}
function apply(next) {
  const update = () => showPage(1, size.value, next);
  if (props.loadPage) admin.navigate(update);
  else update();
}
function resizePage(pageSize, target) {
  showPage(target, pageSize).catch(error => { admin.status.value = error.message; });
}
onMounted(() => {
  if (props.loadPage) resizePage(50, 1);
});
</script>

<template>
  <AtlasLayout :label="title" :busy="busy" :selection="selection" :page="page" :page-size="size" @resize-page="resizePage">
    <template #list>
      <AtlasHeader :title="title" :unit="unit" :total="total">
        <template #filters>
          <AtlasFilters :fields="fields" :options="options" :busy="busy" :placeholder="placeholder" @apply="apply" />
        </template>
        <template v-if="$slots.actions" #default><slot name="actions" /></template>
      </AtlasHeader>
      <div class="atlas-list" :class="prefix + '-list'">
        <table class="table table-hover align-middle mb-0" :class="{'player-table': fields.user_id}" :aria-label="unit + '列表'">
          <AtlasOptions :fields="columns" :options="options" :busy="busy" @apply="apply" />
          <tbody>
            <tr v-for="row in rows" :key="row.id" class="atlas-entry" :class="{'table-primary': selection === row.id}"
              @click="!busy && emit('select', row.id)">
              <td v-for="(field, key, index) in columns" :key="key" :class="{'text-end': index > 1}">
                <button v-if="key === 'name' || key === 'user_id'" type="button" class="atlas-choice"
                  :aria-pressed="selection === row.id" :disabled="busy">
                  <ResourceCard v-if="cardKind" :kind="cardKind" :entry="row" compact />
                  <span v-else class="d-block" :title="row.name">{{ row.name }}</span>
                </button>
                <StateIcon v-else-if="field.icons" :label="row[key]" />
                <small v-else :title="String(row[key] ?? '')">{{ row[key] }}</small>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="!rows.length && !busy" class="text-secondary text-center my-4">
          {{ Object.keys(options).length ? "没有匹配记录" : empty }}
        </p>
      </div>
      <Pagination v-if="pages > 1" :prefix="prefix" :label="unit" :page="page" :pages="pages" :busy="busy" :load="showPage" />
    </template>
    <slot />
  </AtlasLayout>
</template>
