<script setup>
import { computed } from "vue";

const props = defineProps({ fields: Object, options: Object, busy: Boolean });
const emit = defineEmits(["apply"]);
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
</script>

<template>
  <thead class="atlas-columns">
    <tr>
      <th v-for="(field, key, index) in fields" :key="key" scope="col"
        :class="{'text-end': index > 1, 'has-filter': condition(key) != null}"
        :title="field.choices?.[condition(key)] ?? condition(key)"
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
        </div>
      </th>
    </tr>
  </thead>
</template>
