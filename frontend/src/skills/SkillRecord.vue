<script setup>
import { libraries } from "./api.js";
import { api as characterApi } from "../characters/api.js";
import PreviewImage from "../characters/PreviewImage.vue";
import { inject, reactive, watch } from "vue";
const props = defineProps({ typeName: String, symbol: String, example: String, effectId: Number, record: { type: Object, required: true }, disabled: {type: Boolean, default: false} });
const emit = defineEmits(["saved", "delete", "effect"]);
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
  <tr v-if="record.kind === 'skill'">
    <th scope="row">{{ record.id }}</th>
    <td class="skill-type">
      <div>{{ typeName || "未命名" }} · {{ record.param.em_cnattypeid }}</div>
      <small class="text-body-secondary" :title="example && '资料例名 ' + example">{{ symbol }}</small>
    </td>
    <td><input v-model="form.name" class="form-control form-control-sm" :aria-label="'名称 ' + record.id"
      maxlength="100" required :disabled="disabled" @input="stage"></td>
    <td><textarea v-model="form.description" class="form-control form-control-sm" :aria-label="'说明 ' + record.id"
      rows="2" maxlength="1000" :disabled="disabled" @input="stage"></textarea></td>
    <td><button v-if="effectId != null" type="button" class="btn btn-link btn-sm p-0"
      :disabled="disabled" @click="emit('effect', effectId)">#{{ effectId }}</button><span v-else>—</span></td>
    <td><button class="btn btn-outline-danger btn-sm text-nowrap" type="button"
      :disabled="disabled" @click="emit('delete')">删除</button></td>
  </tr>
  <form v-else @submit.prevent>
    <h3>必杀 #{{ record.id }}</h3>
    <figure v-if="Number.isInteger(record.param.em_geo) && record.param.em_geo >= 1 && record.param.em_geo <= 20">
      <PreviewImage loading="lazy" :src="`${characterApi.specialTypes}/${record.param.em_geo - 1}/icon?attribute=0`" alt="必杀类型图标" />
      <figcaption>{{ typeName }}（属性 0 示例，实际颜色取决于武将）</figcaption>
    </figure>
    <p v-else>该必杀类型没有已确认的图标。</p>
    <p>网络值 {{ record.param.em_geo }}；参数未确认</p>
    <label>名称 <input v-model="form.name" maxlength="100" required :disabled="disabled" @input="stage"></label>
    <label>说明 <textarea v-model="form.description" maxlength="1000" :disabled="disabled" @input="stage"></textarea></label>
    <button class="btn btn-outline-danger btn-sm" type="button" :disabled="disabled" @click="emit('delete')">删除</button>
  </form>
</template>
<style scoped>
.skill-type { overflow-wrap: anywhere; min-width: 10rem; max-width: 20rem; }
</style>
