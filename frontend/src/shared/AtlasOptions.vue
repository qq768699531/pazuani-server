<script setup>
import { computed, ref, watch } from "vue";

const props = defineProps({ fields: Object, options: Object, busy: Boolean });
const emit = defineEmits(["apply"]);
const open = ref(false), draft = ref({});
const filters = computed(() => Object.entries(props.fields).filter(([, field]) => field.choices || field.number));
const summary = computed(() => {
  const { sort, desc } = props.options;
  const parts = sort ? [props.fields[sort].label + (desc ? " ↓" : " ↑")] : [];
  for (const [key, field] of filters.value) {
    const value = props.options[key];
    if (value != null) parts.push(field.label + " " + (field.choices?.[value] ?? value));
  }
  return parts.join(" · ");
});
function toggle() {
  draft.value = {...props.options};
  open.value = !open.value;
}
watch(() => props.options, () => { open.value = false; });
function apply() {
  const options = {};
  if (draft.value.sort) {
    options.sort = draft.value.sort;
    if (draft.value.desc) options.desc = "1";
  }
  for (const [key] of filters.value) {
    const value = draft.value[key];
    if (value != null && value !== "") options[key] = String(value);
  }
  emit("apply", options);
}
</script>

<template>
  <div class="mb-2">
    <div class="d-flex align-items-center gap-2">
      <button type="button" class="btn btn-sm text-start flex-grow-1"
        :class="summary ? 'btn-outline-primary' : 'btn-outline-secondary'"
        :aria-expanded="open" :disabled="busy" @click="toggle">
        {{ open ? '▾' : '▸' }} 排序与筛选<span v-if="summary"> · {{ summary }}</span>
      </button>
      <button v-if="summary" type="button" class="btn btn-sm btn-link text-nowrap" :disabled="busy"
        @click="emit('apply', {})">重置</button>
    </div>
    <form v-if="open" class="mt-2" aria-label="排序与筛选" @submit.prevent="apply">
      <fieldset class="row g-2 small" :disabled="busy">
        <label class="col-6">排序依据
          <select v-model="draft.sort" class="form-select form-select-sm" aria-label="排序依据">
            <option :value="undefined">默认顺序</option>
            <option v-for="(field, key) in fields" :key="key" :value="key">{{ field.label }}</option>
          </select>
        </label>
        <label class="col-6">顺序
          <select v-model="draft.desc" class="form-select form-select-sm" aria-label="顺序" :disabled="!draft.sort">
            <option :value="undefined">升序</option><option value="1">降序</option>
          </select>
        </label>
        <label v-for="[key, field] in filters" :key="key" class="col-6">{{ field.label }}
          <input v-if="field.number" v-model="draft[key]" type="number" min="0" max="2147483647"
            class="form-control form-control-sm" :aria-label="'筛选' + field.label" placeholder="全部">
          <select v-else v-model="draft[key]" class="form-select form-select-sm" :aria-label="'筛选' + field.label">
            <option :value="undefined">全部</option>
            <option v-for="(text, value) in field.choices" :key="value" :value="String(value)">{{ text }}</option>
          </select>
        </label>
        <div class="col-12 text-end">
          <button type="button" class="btn btn-sm btn-link" @click="open = false">取消</button>
          <button type="submit" class="btn btn-sm btn-primary">应用</button>
        </div>
      </fieldset>
    </form>
  </div>
</template>
