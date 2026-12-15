<script setup>
import { inject, reactive, watch } from "vue";
import { integer } from "../context.js";

const props = defineProps({
  queueKey: {type: String, required: true},
  record: {type: Object, required: true},
  fields: {type: Array, required: true},
  endpoint: {type: String, required: true},
  identity: {type: Object, default: () => ({})},
});
const admin = inject("admin"), form = reactive({});
let base, revision;
const snapshot = () => Object.fromEntries(props.fields.map(field => [
  field.key, field.type === "checkbox" ? Boolean(form[field.key]) : String(form[field.key] ?? ""),
]));
watch(() => props.record, record => {
  if (admin.queue.entries.has(props.queueKey)) return;
  Object.assign(form, record.values);
  base = snapshot();
  revision = record.revision;
}, {immediate: true});
function stage() {
  admin.queue.stage(props.queueKey, base, snapshot(), revision, async (previous, next, expected) => {
    const changes = {};
    for (const field of props.fields) {
      if (previous[field.key] === next[field.key]) continue;
      const value = next[field.key];
      if (field.type === "number") {
        changes[field.key] = integer(value, field.min ?? 0, field.max ?? 2147483647, field.label);
      } else if (field.type === "decimal") {
        const number = Number(value);
        if (value.trim() === "" || !Number.isFinite(number) || number < field.min || number > field.max)
          throw new Error(`${field.label}超出范围`);
        changes[field.key] = number;
      } else changes[field.key] = value;
    }
    return (await admin.post(props.endpoint, {...props.identity, changes, expected})).revision;
  }, (saved, token) => { base = saved; revision = token; });
}
</script>
<template>
  <form @submit.prevent>
    <label v-for="field in fields" :key="field.key">{{ field.label }}
      <textarea v-if="field.type === 'textarea'" v-model="form[field.key]" :maxlength="field.maxlength" @input="stage"></textarea>
      <input v-else-if="field.type === 'checkbox'" v-model="form[field.key]" type="checkbox" @change="stage">
      <input v-else v-model="form[field.key]" :type="field.type === 'decimal' ? 'number' : field.type || 'text'"
        :min="field.min ?? 0" :max="field.max ?? 2147483647" :step="field.type === 'decimal' ? 'any' : undefined"
        :maxlength="field.maxlength" @input="stage">
    </label>
  </form>
</template>
