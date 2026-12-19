<script setup>
import { api } from "./api.js";
import { computed, inject, onMounted, ref, watch, onUnmounted } from "vue";
const admin = inject("admin");
const rows = ref([]), search = ref(""), loading = ref(false);
const matches = computed(() => rows.value.filter(row =>
  String(row.item_id).includes(search.value) || row.values.name.includes(search.value)));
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
function canDiscard() {
  return !dirty.value || confirm(discardPrompt);
}
async function load() {
  if (!canDiscard()) return;
  loading.value = true;
  try {
    rows.value = (await admin.request(api.items)).items;
    select(rows.value.find(row => row.item_id === draft.value.item_id));
  } catch (error) { admin.status.value = error.message; }
  finally { loading.value = false; }
}
onMounted(load);
async function save(remove = false) {
  const { item_id, values, revision } = draft.value;
  if (remove && !confirm(`删除道具 ${item_id} 的主表记录？玩家库存将保留。`)) return;
  admin.definitionBusy.value = true;
  try {
    const result = await admin.post(api.items, {item_id, values: remove ? null : values, expected: revision});
    rows.value = rows.value.filter(row => row.item_id !== item_id);
    if (!remove) {
      rows.value.push(result);
      rows.value.sort((a, b) => a.item_id - b.item_id);
    }
    select(remove ? empty() : result);
    admin.status.value = remove ? "已删除主表记录" : "已保存道具";
  } catch (error) { admin.status.value = error.message; }
  finally { admin.definitionBusy.value = false; }
}
</script>
<template>
  <div class="layout">
    <section>
      <h2>道具主表（{{ rows.length }}）</h2>
      <label>搜索 ID 或名称<input v-model.trim="search" type="search"></label>
      <div class="d-flex gap-2">
        <button class="btn btn-primary btn-sm" :disabled="loading || admin.definitionBusy.value" @click="canDiscard() && select()">新增道具</button>
        <button class="btn btn-outline-secondary btn-sm" :disabled="loading || admin.definitionBusy.value" @click="load">重新读取</button>
      </div>
      <ul class="mt-3 overflow-auto" style="max-height: 52vh">
        <li v-for="row in matches" :key="row.item_id">
          <button class="btn btn-outline-primary btn-sm" :class="{active: draft.revision === row.revision}"
            :disabled="loading || admin.definitionBusy.value" @click="canDiscard() && select(row)">
            {{ row.item_id }} · {{ row.values.name }}
          </button>
        </li>
      </ul>
      <p v-if="!loading && !matches.length">{{ rows.length ? "没有匹配的道具" : "暂无主表记录，沿用库存参数" }}</p>
    </section>
    <section>
      <h2>{{ draft.revision ? "编辑道具" : "新增道具" }}{{ dirty ? " · 未保存" : "" }}</h2>
      <p class="text-body-secondary">测试兼容配置。道具 ID 和使用类型均匹配时覆盖库存显示参数，数量和消耗规则保持不变。</p>
      <form @submit.prevent="save()">
        <fieldset :disabled="loading || admin.definitionBusy.value">
          <label>道具 ID<input v-model="draft.item_id" type="number" required min="0" max="2147483647" :disabled="!!draft.revision"></label>
          <label>名称<input v-model="draft.values.name" required maxlength="128"></label>
          <label>说明<textarea v-model="draft.values.txt" maxlength="2048"></textarea></label>
          <label v-for="[field, label] in [['use_item_id', '使用类型 ID'], ['ctgry_id', '分类 ID'], ['icon_id', '图标 ID']]" :key="field">
            {{ label }}<input v-model="draft.values[field]" type="number" required min="0" max="2147483647">
          </label>
          <button class="btn btn-primary" :disabled="!dirty">保存</button>
          <button v-if="draft.revision" type="button" class="btn btn-outline-danger ms-2" @click="save(true)">删除记录</button>
        </fieldset>
      </form>
    </section>
  </div>
</template>
