<script setup>
import StateIcon from "../shared/StateIcon.vue";
import { computed, inject, onActivated, onMounted, onUnmounted, ref } from "vue";
import EditableFields from "../shared/EditableFields.vue";
import { api } from "./api.js";

const emit = defineEmits(["configured"]);
const props = defineProps({kind: {type: String, required: true}, toggleTarget: Object, disabled: Boolean});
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
  {key: "title", label: "标题", maxlength: 100},
  ...(props.kind === "boss" ? [
    {key: "price", label: "单抽价格（平台币，0 为免费）", type: "number", min: 0, max: 2147483647},
    {key: "stock", label: "stock（原值返回，不扣减）", type: "number", min: 0, max: 2147483647},
  ] : []),
  ...(config.value?.values.daily_free != null ? [
    {key: "daily_free", label: "每日免费单抽次数", type: "number", min: 0, max: 2147483647},
  ] : []),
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
  emit("configured", props.kind, data);
  offset = data.server_time - Math.floor(Date.now() / 1000);
  config.value = {...data, values: {...values, starts_at: display(values.starts_at), ends_at: display(values.ends_at)}};
  syncClock();
}
const switching = ref(false);
async function toggle() {
  if (switching.value || props.disabled) return;
  switching.value = true;
  admin.definitionBusy.value = true;
  error.value = "";
  try {
    await admin.queue.tick();
    if (admin.queue.pending()) {
      error.value = "请先完成当前设置的保存。";
      return;
    }
    const current = config.value;
    const changes = {enabled: !current.values.enabled};
    if (changes.enabled && current.switch_token) {
      const names = Object.entries(current.conflicts).map(([id, title]) => title + " (" + id + ")").join("、");
      if (!confirm("共用入口的开放时间重叠。立即关闭「" + names + "」并启用「" + current.values.title + "」？")) return;
      changes.switch_token = current.switch_token;
    }
    accept(await admin.post(api.gachaConfig, {kind: props.kind, changes, expected: current.revision}));
  } catch (reason) {
    await load();
    error.value = reason.message;
  } finally {
    switching.value = false;
    admin.definitionBusy.value = false;
  }
}
async function load() {
  error.value = "";
  try {
    accept(await admin.request(api.gachaConfig + "?kind=" + props.kind));
  } catch (reason) { error.value = reason.message; }
}
defineExpose({load});
onActivated(() => { if (config.value && !admin.queue.entries.has(key)) load(); });
onMounted(() => { load(); timer = setInterval(syncClock, 1000); });
onUnmounted(() => clearInterval(timer));
</script>
<template>
  <Teleport v-if="config" :to="toggleTarget" :disabled="!toggleTarget">
    <StateIcon :label="config.values.enabled ? '关闭卡池' : '启用卡池'"
      :pressed="config.values.enabled" :icon="config.values.enabled ? 'on' : 'off'"
      :disabled="disabled || switching || expired || config.empty" @click="toggle" />
  </Teleport>
  <fieldset :disabled="disabled || switching">
    <legend>抽卡设置 <StateIcon v-if="config" :label="status" /></legend>
    <p v-if="kind !== 'boss'" class="small text-warning-emphasis">此入口已停用。后台保存的配置不会开放客户端抽取。</p>
    <div v-if="config?.cost" class="small mb-1">
      消耗 {{ config.cost }} <span v-if="config.item_id != null" class="text-secondary">#{{ config.item_id }}</span>
    </div>
    <small class="text-secondary">{{ zone }} · 留空不限时 · 自动保存</small>
    <p v-if="config?.empty" class="small mb-1">请先添加成员并保存名单，再启用卡池。</p>
    <p v-else-if="expired" class="small mb-1">更新或清空结束时间并保存后，可重新启用。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <EditableFields v-if="config" :queue-key="key" :record="config" :fields="fields"
      :identity="{kind}" @saved="accept" :endpoint="api.gachaConfig" />
  </fieldset>
</template>
