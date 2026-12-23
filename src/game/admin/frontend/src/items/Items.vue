<script setup>
import StateIcon from "../shared/StateIcon.vue";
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
const draft = ref(null), original = ref(null);
const dirty = computed(() => JSON.stringify(original.value) !== JSON.stringify(draft.value));
const discardPrompt = "放弃未保存的道具修改？";
watch(dirty, value => { admin.unsavedPrompt.value = value ? discardPrompt : ""; }, {flush: "sync"});
onUnmounted(() => { admin.unsavedPrompt.value = ""; });
function select(row) {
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
async function save() {
  if (!draft.value || !dirty.value) return;
  const { item_id, values, revision } = draft.value;
  admin.definitionBusy.value = true;
  try {
    const result = await admin.post(api.items, {item_id, values, expected: revision});
    rows.value = rows.value.map(row => row.item_id === item_id ? result : row);
    select(result);
    admin.status.value = "已保存道具";
  } catch (error) { admin.status.value = error.message; }
  finally { admin.definitionBusy.value = false; }
}
</script>
<template>
  <TextAtlas card-kind="item" title="道具图鉴" unit="道具" prefix="item" placeholder="道具 ID 或名称" empty="暂无道具记录"
    :fields="fields" :entries="entries" :selection="draft?.item_id ?? null"
    :busy="loading || admin.definitionBusy.value" @select="choose">
    <template #actions>
      <button class="btn btn-primary" type="submit" form="item-form" :disabled="loading || admin.definitionBusy.value || !dirty">保存</button>
    </template>
    <p v-if="!draft" class="text-body-secondary">请选择道具</p>
    <section v-else aria-label="道具详情">
      <h2>编辑道具 <StateIcon v-if="dirty" label="未保存" /></h2>
      <p class="form-hint">道具 ID 和使用类型固定。修改名称、说明、分类和图标不会改变持有数量。</p>
      <form id="item-form" @submit.prevent="save()">
        <fieldset class="item-fields" :disabled="loading || admin.definitionBusy.value">
          <label>道具 ID<input :value="draft.item_id" disabled></label>
          <label>名称<input v-model="draft.values.name" required maxlength="128"></label>
          <label>说明<textarea v-model="draft.values.txt" maxlength="2048"></textarea></label>
          <label>使用类型 ID<input :value="draft.values.use_item_id" disabled></label>
          <label v-for="[field, label] in [['ctgry_id', '分类 ID'], ['icon_id', '图标 ID']]" :key="field">
            {{ label }}<input v-model="draft.values[field]" type="number" required min="0" max="2147483647">
          </label>
        </fieldset>
      </form>
    </section>
  </TextAtlas>
</template>
