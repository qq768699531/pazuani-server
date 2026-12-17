<script setup>
import { api } from "./api.js";
import { inject, reactive, watch } from "vue";
const props = defineProps({ record: { type: Object, required: true }, disabled: {type: Boolean, default: false} });
const emit = defineEmits(["saved", "delete"]);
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
    return (await admin.post(api.skills, {id: record.id, kind: record.kind, ...next, expected: previous})).revision;
  }, (saved, revision) => { base = saved; emit("saved", revision); });
}
</script>
<template>
  <form @submit.prevent>
    <h3>{{ record.kind === 'skill' ? '普通技能' : '必杀' }} #{{ record.id }}</h3>
    <p>网络值 {{ record.kind === 'skill' ? record.param.em_cnattypeid : record.param.em_geo }}{{ record.kind === 'special' ? '；参数未确认' : '' }}</p>
    <label>名称 <input v-model="form.name" maxlength="100" required :disabled="disabled" @input="stage"></label>
    <label>说明 <textarea v-model="form.description" maxlength="1000" :disabled="disabled" @input="stage"></textarea></label>
    <button class="btn btn-outline-danger btn-sm" type="button" :disabled="disabled" @click="emit('delete')">删除</button>
  </form>
</template>
