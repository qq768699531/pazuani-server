<script setup>
import { computed, inject, onMounted, onUnmounted, ref } from "vue";
import { discardAndReload } from "../context.js";
import EditableFields from "../shared/EditableFields.vue";
import { api } from "./api.js";

const props = defineProps({kind: {type: String, required: true}});
const admin = inject("admin"), config = ref(null), error = ref("");
const key = "gacha-config-" + props.kind;
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
function display(seconds) {
  if (seconds == null) return "";
  const date = new Date(seconds * 1000);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
}
function serialize(value) {
  if (!value) return null;
  const seconds = Date.parse(value) / 1000;
  if (!Number.isInteger(seconds) || display(seconds) !== (value.length === 16 ? value + ":00" : value))
    throw new Error("请检查开放时间和时区");
  return seconds;
}
const now = ref(0), saved = ref(null);
let offset = 0, timer;
const expired = computed(() => saved.value?.ends_at != null && now.value >= saved.value.ends_at);
const status = computed(() => {
  if (config.value?.empty) return "空池已关闭";
  if (expired.value) return "已到期";
  if (!saved.value?.enabled) return "已禁用";
  return saved.value.starts_at != null && now.value < saved.value.starts_at ? "未开始" : "开放中";
});
const fields = computed(() => [
  {key: "enabled", label: "启用卡池", type: "checkbox", disabled: expired.value || config.value?.empty},
  {key: "title", label: "标题", maxlength: 100},
  {key: "starts_at", label: "开放时间", type: "datetime-local", step: 1, serialize},
  {key: "ends_at", label: "结束时间", type: "datetime-local", step: 1, serialize},
  {key: "description", label: "说明", type: "textarea", maxlength: 1000},
]);
function syncClock() {
  now.value = Math.floor(Date.now() / 1000) + offset;
  if (expired.value && config.value?.values.enabled && !admin.queue.entries.has(key)) {
    config.value = {...config.value, values: {...config.value.values, enabled: false}};
  }
}
function accept(data) {
  const values = data.values;
  saved.value = values;
  offset = data.server_time - Math.floor(Date.now() / 1000);
  config.value = {...data, values: {...values, starts_at: display(values.starts_at), ends_at: display(values.ends_at)}};
  syncClock();
}
async function load() {
  error.value = "";
  try {
    accept(await admin.request(api.gachaConfig + "?kind=" + props.kind));
  } catch (reason) { error.value = reason.message; }
}
defineExpose({load});
onMounted(() => { load(); timer = setInterval(syncClock, 1000); });
onUnmounted(() => clearInterval(timer));
</script>
<template>
  <fieldset>
    <legend>抽卡设置 <span v-if="config" class="badge" :class="status === '开放中' ? 'text-bg-success' : 'text-bg-secondary'">{{ status }}</span></legend>
    <div class="d-flex align-items-center justify-content-between gap-2">
      <small class="text-secondary">{{ zone }} · 留空不限时 · 自动保存</small>
      <button class="btn btn-link btn-sm" type="button" @click="discardAndReload(admin, [key], load)">重新读取</button>
    </div>
    <p v-if="config?.empty" class="small mb-1">请先添加武将、选用方案并保存，再启用卡池。</p>
    <p v-else-if="expired" class="small mb-1">更新或清空结束时间并保存后，可重新启用。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <EditableFields v-if="config" :queue-key="key" :record="config" :fields="fields"
      :identity="{kind}" @saved="accept" :endpoint="api.gachaConfig" />
  </fieldset>
</template>
