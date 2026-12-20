<script setup>
import { nextTick, ref } from "vue";

const props = defineProps({ fields: Object, options: Object, busy: Boolean });
const emit = defineEmits(["apply"]);
const editing = ref(null);

function sort(key) {
  const { sort, desc, ...next } = props.options;
  if (sort !== key) next.sort = key;
  else if (!desc) Object.assign(next, {sort: key, desc: "1"});
  editing.value = null;
  emit("apply", next);
}
function toggle(key, event) {
  const cell = event.currentTarget.closest("th");
  if (props.options[key] != null) return cell.querySelector("select, input").focus();
  editing.value = editing.value === key ? null : key;
  if (editing.value) nextTick(() => cell.querySelector("select, input")?.focus());
}
function filter(key, input) {
  if (!input.reportValidity()) return;
  const next = {...props.options};
  if (input.value === "") delete next[key];
  else next[key] = input.type === "number" ? String(input.valueAsNumber) : input.value;
  editing.value = null;
  // Keep the applied value until navigation and the request succeed.
  input.value = props.options[key] ?? "";
  if (next[key] !== props.options[key]) emit("apply", next);
}
</script>

<template>
  <thead class="atlas-columns">
    <tr>
      <th v-for="(field, key, index) in fields" :key="key" scope="col"
        :class="{'text-end': index > 1, 'has-filter': options[key] != null}"
        :aria-sort="options.sort === key ? (options.desc ? 'descending' : 'ascending') : undefined">
        <div class="column-actions" :class="{'justify-content-end': index > 1}">
          <button v-if="field.sortable !== false" type="button" class="column-sort" :disabled="busy"
            :aria-label="'按' + field.label + '排序'" :title="'按' + field.label + '排序，依次切换升序、降序和默认顺序'"
            @click="sort(key)">{{ field.short || field.label }}</button>
          <span v-else>{{ field.label }}</span>
          <button v-if="field.choices || field.number" type="button" class="column-filter" :disabled="busy"
            :title="'筛选' + field.label" :aria-label="'筛选' + field.label"
            :aria-expanded="editing === key || options[key] != null"
            @click="toggle(key, $event)">
            <svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M1 2h14L9.5 8v5L6.5 15V8Z" stroke="currentColor" stroke-linejoin="round"/>
            </svg>
          </button>
        </div>
        <template v-if="editing === key || options[key] != null">
          <select v-if="field.choices" class="column-value" :aria-label="field.label + '条件'"
            :value="options[key] ?? ''" :disabled="busy" @change="filter(key, $event.target)" @keydown.esc="editing = null">
            <option value="">全部</option>
            <option v-for="(text, value) in field.choices" :key="value" :value="String(value)">{{ text }}</option>
          </select>
          <input v-else type="number" min="0" max="2147483647" class="column-value"
            :aria-label="field.label + '条件'" placeholder="全部" :disabled="busy" :value="options[key] ?? ''"
            @change="filter(key, $event.target)" @keydown.enter.prevent="$event.target.blur()"
            @keydown.esc="$event.target.value = options[key] ?? ''; editing = null">
        </template>
        <button v-if="index === 0 && Object.keys(options).length" type="button" class="column-reset"
          :disabled="busy" title="重置排序和筛选" aria-label="重置排序和筛选" @click="editing = null; emit('apply', {})">重置</button>
      </th>
    </tr>
  </thead>
</template>
