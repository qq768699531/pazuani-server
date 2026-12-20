<script setup>
import { api } from "./api.js";
import TextAtlas from "../shared/TextAtlas.vue";
import { computed, inject, onMounted, ref, watch, onUnmounted } from "vue";
const admin = inject("admin");
const rows = ref([]), loading = ref(false);
const fields = computed(() => {
  const choices = key => Object.fromEntries(rows.value.map(row => [row.values[key], row.values[key]]));
  return {id: {number: true, label: "道具 ID", short: "ID"}, name: {label: "名称"},
    ctgry_id: {label: "分类 ID", short: "分类", choices: choices("ctgry_id")},
    use_item_id: {label: "使用类型 ID", short: "类型", choices: choices("use_item_id")},
    icon_id: {label: "图标 ID", short: "图标", number: true}};
});
const entries = computed(() => rows.value.map(row => ({
  ...row.values, id: row.item_id,
})));
const empty = () => ({item_id: "", revision: null,
  values: {use_item_id: 0, name: "", txt: "", ctgry_id: 0, icon_id: 0}});
const draft = ref(empty()), original = ref(empty());
const dirty = computed(() => JSON.stringify(original.value) !== JSON.stringify(draft.value));
const discardPrompt = "放弃未保存的道具修改？";
watch(dirty, value => { admin.unsavedPrompt.value = value ? discardPrompt : ""; }, {flush: "sync"});
onUnmounted(() => { admin.unsavedPrompt.value = ""; });
function select(row = empty()) {
  original.value = row;
  draft.value = JSON.parse(JSON.stringify(row));
}
function choose(id) {
  if (!dirty.value || confirm(discardPrompt)) select(rows.value.find(row => row.item_id === id));
}
async function load() {
  loading.value = true;
  try {
    rows.value = (await admin.request(api.items)).items;
  } catch (error) { admin.status.value = error.message; }
  finally { loading.value = false; }
}
onMounted(load);
async function save(remove = false) {
  const { item_id, values, revision } = draft.value;
  if (remove && !confirm(`删除道具 #${item_id}“${values.name}”？玩家库存将保留。`)) return;
  admin.definitionBusy.value = true;
  try {
    const result = await admin.post(api.items, {item_id, values: remove ? null : values, expected: revision});
    rows.value = rows.value.filter(row => row.item_id !== item_id);
    if (!remove) {
      rows.value.push(result);
      rows.value.sort((a, b) => a.item_id - b.item_id);
    }
    select(remove ? empty() : result);
    admin.status.value = remove ? "已删除道具" : "已保存道具";
  } catch (error) { admin.status.value = error.message; }
  finally { admin.definitionBusy.value = false; }
}
</script>
<template>
  <TextAtlas card-kind="item" title="道具图鉴" unit="道具" prefix="item" placeholder="道具 ID 或名称" empty="暂无道具记录"
    :fields="fields" :entries="entries" :selection="draft.revision ? draft.item_id : null"
    :busy="loading || admin.definitionBusy.value" @select="choose">
    <template #actions>
      <button class="btn btn-primary" type="submit" form="item-form" :disabled="loading || admin.definitionBusy.value || !dirty">保存</button>
      <button class="btn btn-outline-primary" :disabled="loading || admin.definitionBusy.value" @click="choose()">新增道具</button>
      <button class="btn btn-outline-danger" :disabled="loading || admin.definitionBusy.value || !draft.revision" @click="save(true)">删除记录</button>
    </template>
    <section aria-label="道具详情">
      <h2>{{ draft.revision ? "编辑道具" : "新增道具" }}{{ dirty ? " · 未保存" : "" }}</h2>
      <p class="form-hint">道具 ID 和使用类型均匹配时更新库存显示，数量和消耗规则保持不变。</p>
      <form id="item-form" @submit.prevent="save()">
        <fieldset class="item-fields" :disabled="loading || admin.definitionBusy.value">
          <label>道具 ID<input v-model="draft.item_id" type="number" required min="0" max="2147483647" :disabled="!!draft.revision"></label>
          <label>名称<input v-model="draft.values.name" required maxlength="128"></label>
          <label>说明<textarea v-model="draft.values.txt" maxlength="2048"></textarea></label>
          <label v-for="[field, label] in [['use_item_id', '使用类型 ID'], ['ctgry_id', '分类 ID'], ['icon_id', '图标 ID']]" :key="field">
            {{ label }}<input v-model="draft.values[field]" type="number" required min="0" max="2147483647">
          </label>
        </fieldset>
      </form>
    </section>
  </TextAtlas>
</template>
