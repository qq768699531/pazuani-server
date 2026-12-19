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
function setLevel(input) {
  if (!input.reportValidity()) return;
  const baseName = form.name.replace(/\s*LV\s*[0-9]+$/i, "").trimEnd();
  form.name = input.value ? baseName + "LV" + input.valueAsNumber : baseName;
  stage();
}
function stage() {
  const record = props.record;
  admin.queue.stage(`skill:${record.kind}:${record.id}`, base, {...form}, null, async (previous, next) => {
    return (await admin.post(libraries[record.kind].records, {id: record.id, kind: record.kind, ...next, expected: previous})).revision;
  }, (saved, revision) => { base = saved; Object.assign(record, saved); emit("saved", revision); });
}
</script>
<template>
  <form class="record-text" @submit.prevent>
    <label>{{ record.kind === "skillType" ? "类型名称" : "名称" }}
      <input v-model="form.name" maxlength="100" required :disabled="disabled" @input="stage">
    </label>
    <label v-if="record.kind === 'skill'">技能等级
      <input type="number" min="1" max="2147483647" step="1" :value="form.name.match(/LV\s*([0-9]+)$/i)?.[1] || ''"
        :disabled="disabled" placeholder="无等级" @change="setLevel($event.target)">
      <small class="text-secondary">仅更新名称中的 LV 后缀，参数单独保存。</small>
    </label>
    <label>说明
      <textarea v-model="form.description" maxlength="1000" rows="2" :disabled="disabled" @input="stage"></textarea>
    </label>
  </form>
</template>

<style scoped>
.record-text label > input, .record-text label > textarea { width: 100%; }
</style>
