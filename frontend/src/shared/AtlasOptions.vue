<script setup>
import { computed, nextTick, ref } from "vue";

const props = defineProps({ fields: Object, options: Object, busy: Boolean, placeholder: String });
const emit = defineEmits(["apply"]);
const dialog = ref(null), draft = ref(null);
const filters = computed(() => Object.entries(props.fields).filter(([, field]) => field.choices || field.number));
const keywordColumn = computed(() => props.fields.user_id ? "user_id" : "name");

function sort(key) {
  const { sort, desc, ...next } = props.options;
  if (sort !== key) next.sort = key;
  else if (!desc) Object.assign(next, {sort: key, desc: "1"});
  emit("apply", next);
}
function condition(key) {
  const low = props.options[key + "_min"], high = props.options[key + "_max"];
  if (low != null || high != null) return (low ?? "不限") + " – " + (high ?? "不限");
  return props.options[key === keywordColumn.value ? "search" : key];
}
function tooltip(key, field) {
  const value = condition(key);
  const label = key === keywordColumn.value ? props.placeholder || "关键词" : field.label;
  return value == null ? "筛选" + label : label + " · " + (field.choices?.[value] ?? value);
}
async function open(key) {
  draft.value = {...props.options};
  await nextTick();
  if (!dialog.value) return;
  dialog.value.showModal();
  const name = key === keywordColumn.value ? "search" : props.fields[key].number ? key + "_min" : key;
  dialog.value.querySelector("form").elements.namedItem(name)?.focus();
}
function reversed(key) {
  const low = draft.value[key + "_min"], high = draft.value[key + "_max"];
  return low != null && low !== "" && high != null && high !== "" && Number(low) > Number(high);
}
function apply() {
  if (filters.value.some(([key]) => reversed(key))) return;
  const next = {...draft.value};
  for (const key of Object.keys(next)) {
    const value = String(next[key]).trim();
    if (value) next[key] = value;
    else delete next[key];
  }
  dialog.value.close();
  emit("apply", next);
}
</script>

<template>
  <thead class="atlas-columns">
    <tr>
      <th v-for="(field, key, index) in fields" :key="key" scope="col"
        :class="{'text-end': index > 1, 'has-filter': condition(key) != null}"
        :aria-sort="options.sort === key ? (options.desc ? 'descending' : 'ascending') : undefined">
        <div class="column-actions" :class="{'justify-content-end': index > 1}">
          <button v-if="field.sortable !== false" type="button" class="column-sort" :disabled="busy"
            :aria-label="'按' + field.label + '排序'" :title="'按' + field.label + '排序，依次切换升序、降序和默认顺序'"
            @click="sort(key)">
            {{ field.short || field.label }}
            <svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true" fill="none"
              stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <path v-if="options.sort !== key" d="M5 16V4m-3 3 3-3 3 3m7-3v12m-3-3 3 3 3-3"/>
              <path v-else :transform="options.desc ? 'rotate(180 10 10)' : undefined" d="M10 17V3M4 9l6-6 6 6"/>
            </svg>
          </button>
          <span v-else>{{ field.label }}</span>
          <button v-if="key === keywordColumn || field.choices || field.number" type="button"
            class="column-filter" :disabled="busy" aria-haspopup="dialog" :title="tooltip(key, field)"
            :aria-label="key === keywordColumn ? '筛选关键词' : '筛选' + field.label" @click="open(key)">
            <svg width="15" height="15" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M1 2h14L9.5 8v5L6.5 15V8Z" stroke="currentColor" stroke-linejoin="round"/>
            </svg>
          </button>
        </div>
      </th>
    </tr>
  </thead>
  <Teleport to="body">
    <dialog v-if="draft" ref="dialog" class="atlas-filters shadow" aria-label="筛选条件" @close="draft = null">
      <form @submit.prevent="apply">
        <div class="d-flex align-items-center justify-content-between mb-3">
          <h2 class="h5 mb-0">筛选条件</h2>
          <button type="button" class="btn-close" aria-label="关闭" @click="dialog.close()"></button>
        </div>
        <label>关键词
          <input v-model="draft.search" name="search" :placeholder="placeholder" maxlength="100">
        </label>
        <p v-if="filters.some(([, field]) => field.number)" class="small text-body-secondary mb-0">
          范围包含两端，留空表示不限。精确匹配时两端填写相同数字。
        </p>
        <template v-for="[key, field] in filters" :key="key">
          <fieldset v-if="field.number" class="mt-3 mb-0">
            <legend class="small mb-1">{{ field.label }}</legend>
            <div class="d-flex align-items-center gap-2">
              <input v-model="draft[key + '_min']" :name="key + '_min'" type="number" min="0" max="2147483647"
                class="form-control" :aria-label="field.label + '最小值'" :aria-invalid="reversed(key)" placeholder="最小值">
              <span class="text-body-secondary">至</span>
              <input v-model="draft[key + '_max']" :name="key + '_max'" type="number" min="0" max="2147483647"
                class="form-control" :aria-label="field.label + '最大值'" :aria-invalid="reversed(key)" placeholder="最大值">
            </div>
            <small v-if="reversed(key)" role="alert" class="text-danger">最小值不能大于最大值</small>
          </fieldset>
          <label v-else class="mt-3">{{ field.label }}
            <select :name="key" :value="draft[key] ?? ''" @change="draft[key] = $event.target.value">
              <option value="">全部</option>
              <option v-for="(text, value) in field.choices" :key="value" :value="String(value)">{{ text }}</option>
            </select>
          </label>
        </template>
        <div class="d-flex align-items-center gap-2 mt-4">
          <button type="button" class="btn btn-link me-auto px-0" :disabled="busy"
            @click="draft = {}; apply()">全部重置</button>
          <button type="button" class="btn btn-outline-secondary" @click="dialog.close()">取消</button>
          <button type="submit" class="btn btn-primary" :disabled="busy">应用</button>
        </div>
      </form>
    </dialog>
  </Teleport>
</template>
