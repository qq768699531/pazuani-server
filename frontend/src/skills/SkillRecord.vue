<script setup>
import { libraries } from "./api.js";
import { inject, reactive, watch } from "vue";
const props = defineProps({record: {type: Object, required: true}, disabled: Boolean});
const emit = defineEmits(["saved"]);
const admin = inject("admin");
const form = reactive({name: props.record.name, description: props.record.description});
let base = {...form};
watch(() => props.record, record => {
  Object.assign(form, {name: record.name, description: record.description});
  base = {...form};
});
function stage() {
  const record = props.record;
  admin.queue.stage(`skill:${record.kind}:${record.id}`, base, {...form}, null, async (previous, next) => {
    return (await admin.post(libraries[record.kind].records, {id: record.id, kind: record.kind, ...next, expected: previous})).revision;
  }, (saved, revision) => { base = saved; Object.assign(record, saved); emit("saved", revision); });
}
</script>
<template>
  <form class="record-text" @submit.prevent>
    <label>名称
      <input v-model="form.name" maxlength="100" required :disabled="disabled" @input="stage">
    </label>
    <label>说明
      <textarea v-model="form.description" maxlength="1000" rows="2" :disabled="disabled" @input="stage"></textarea>
    </label>
  </form>
</template>

<style scoped>
.record-text label > input, .record-text label > textarea { width: 100%; }
</style>
