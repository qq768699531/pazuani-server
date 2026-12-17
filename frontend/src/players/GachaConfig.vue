<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import EditableFields from "../shared/EditableFields.vue";
const admin = inject("admin"), config = ref(null);
const fields = [
  {key: "enabled", label: "启用本地免费抽卡", type: "checkbox"},
  {key: "title", label: "面板标题", maxlength: 100},
  {key: "description", label: "面板说明", type: "textarea", maxlength: 1000},
  {key: "max_inventory", label: "抽卡允许的库存总上限", type: "number", min: 1},
];
async function load() { config.value = await admin.request(api.gachaConfig); }
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <fieldset><legend>本地抽卡配置</legend>
    <p>仅控制已实现的免费初始角色复制抽卡（1 / 10 次），不是原版卡池。历史结果是幂等发放凭据，不允许改写。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="admin.navigate(load)">刷新抽卡配置</button>
    <EditableFields v-if="config" queue-key="gacha-config" :record="config" :fields="fields" :endpoint="api.gachaConfig" />
  </fieldset>
</template>
