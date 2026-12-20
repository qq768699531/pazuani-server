<script setup>
import StateIcon from "./StateIcon.vue";
import { inject, reactive, watch } from "vue";
import { integer } from "../context.js";

const props = defineProps({
  queueKey: {type: String, required: true},
  record: {type: Object, required: true},
  fields: {type: Array, required: true},
  endpoint: {type: String, required: true},
  identity: {type: Object, default: () => ({})},
  normalizeResponse: {type: Boolean, default: false},
});
const emit = defineEmits(["saved"]);
const admin = inject("admin"), form = reactive({});
let base, revision, response;
const snapshot = () => Object.fromEntries(props.fields.map(field => [
  field.key, field.type === "checkbox" ? Boolean(form[field.key]) : String(form[field.key] ?? ""),
]));
watch(() => props.record, record => {
  if (admin.queue.entries.has(props.queueKey)) return;
  Object.assign(form, record.values);
  base = snapshot();
  revision = record.revision;
}, {immediate: true});
function toggle(field) {
  const next = !Number(form[field.key]);
  form[field.key] = field.type === "checkbox" ? next : Number(next);
  stage();
}
function stage() {
  admin.queue.stage(props.queueKey, base, snapshot(), revision, async (previous, next, expected) => {
    const changes = {};
    for (const field of props.fields) {
      if (previous[field.key] === next[field.key]) continue;
      const value = next[field.key];
      if (field.serialize) changes[field.key] = field.serialize(value);
      else if (field.type === "number") {
        changes[field.key] = integer(value, field.min ?? 0, field.max ?? 2147483647, field.label);
      } else if (field.type === "decimal") {
        const number = Number(value);
        if (value.trim() === "" || !Number.isFinite(number) || number < field.min || number > field.max)
          throw new Error(`${field.label}超出范围`);
        changes[field.key] = number;
      } else changes[field.key] = value;
    }
    response = await admin.post(props.endpoint, {...props.identity, changes, expected});
    return response.revision;
  }, (saved, token) => {
    revision = token;
    if (!props.normalizeResponse) { base = saved; emit("saved", response); return; }
    const canonical = Object.fromEntries(props.fields.map(field => [field.key,
      field.type === "checkbox" ? Boolean(response.values[field.key]) : String(response.values[field.key] ?? "")]));
    for (const key of Object.keys(saved))
      if (snapshot()[key] === saved[key]) form[key] = canonical[key];
    base = canonical;
    emit("saved", response);
    return canonical;
  });
}
</script>
<template>
  <form class="row g-2" @submit.prevent>
    <template v-for="field in fields" :key="field.key">
      <Teleport v-if="field.toggleLabels" :to="field.target" :disabled="!field.target">
        <StateIcon :label="form[field.key] ? field.toggleLabels.off : field.toggleLabels.on"
          :pressed="!!form[field.key]" :icon="form[field.key] ? 'on' : 'off'"
          :disabled="field.disabled" @click="toggle(field)" />
      </Teleport>
      <div v-else-if="field.type === 'checkbox' || (field.type === 'number' && field.max === 1)"
        class="col-auto d-flex align-items-center gap-2">
        <StateIcon :pressed="!!Number(form[field.key])" :icon="Number(form[field.key]) ? 'on' : 'off'"
          :label="field.label || field.key" :disabled="field.disabled"
          @click="toggle(field)" />
        {{ field.label }}
      </div>
      <label v-else class="col-12 col-md-6 col-xl-4">{{ field.label }}
      <textarea v-if="field.type === 'textarea'" v-model="form[field.key]" class="form-control" :maxlength="field.maxlength" @input="stage"></textarea>
      <input v-else v-model="form[field.key]" class="form-control" :type="field.type === 'decimal' ? 'number' : field.type || 'text'"
        :min="field.min ?? 0" :max="field.max ?? 2147483647" :step="field.type === 'decimal' ? 'any' : field.step"
        :maxlength="field.maxlength" @input="stage">
      </label>
    </template>
  </form>
</template>
