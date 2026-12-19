<script setup>
import { libraries } from "./api.js";
import { api as characterApi } from "../characters/api.js";
import PreviewImage from "../characters/PreviewImage.vue";
import { inject, reactive, watch } from "vue";
const props = defineProps({ typeName: String, record: { type: Object, required: true }, disabled: {type: Boolean, default: false} });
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
    return (await admin.post(libraries[record.kind].records, {id: record.id, kind: record.kind, ...next, expected: previous})).revision;
  }, (saved, revision) => { base = saved; emit("saved", revision); });
}
</script>
<template>
  <form @submit.prevent>
    <h3>{{ record.kind === 'skill' ? '普通技能' : '必杀' }} #{{ record.id }}</h3>
    <p v-if="record.kind === 'skill'">{{ typeName }}</p>
    <figure v-else-if="Number.isInteger(record.param.em_geo) && record.param.em_geo >= 1 && record.param.em_geo <= 20">
      <PreviewImage loading="lazy" :src="`${characterApi.specialTypes}/${record.param.em_geo - 1}/icon?attribute=0`" alt="必杀类型图标" />
      <figcaption>{{ typeName }}（属性 0 示例，实际颜色取决于武将）</figcaption>
    </figure>
    <p v-else>该必杀类型没有已确认的图标。</p>
    <p>网络值 {{ record.kind === 'skill' ? record.param.em_cnattypeid : record.param.em_geo }}{{ record.kind === 'special' ? '；参数未确认' : '' }}</p>
    <label>名称 <input v-model="form.name" maxlength="100" required :disabled="disabled" @input="stage"></label>
    <label>说明 <textarea v-model="form.description" maxlength="1000" :disabled="disabled" @input="stage"></textarea></label>
    <button class="btn btn-outline-danger btn-sm" type="button" :disabled="disabled" @click="emit('delete')">删除</button>
  </form>
</template>
