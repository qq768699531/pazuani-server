<script setup>
import StateIcon from "./StateIcon.vue";
import { computed, inject, nextTick, ref, watch } from "vue";
import ResourceCard from "./ResourceCard.vue";
import PreviewImage from "./PreviewImage.vue";
import { modelImage } from "./resources.js";

const props = defineProps({kind: {type: String, required: true}, disabled: Boolean, choices: Array,
  value: [String, Number], label: String, portraitOnly: Boolean});
const emit = defineEmits(["choose"]);
const admin = inject("admin");
const opened = ref(false), dialog = ref(), query = ref(""), page = ref(1), result = ref(null), selected = ref(null);
const busy = ref(false), error = ref("");
const title = computed(() => props.label || (props.kind === "model" ? "模型资源" : "必杀图标（按属性 0 预览）"));
const valueOf = item => item.value ?? item.id;
const current = computed(() => props.choices?.find(item => String(valueOf(item)) === String(props.value)));
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase();
  return props.choices?.filter(item => !term ||
    [item.id, item.name, item.detail, item.description].join(" ").toLowerCase().includes(term)) || [];
});
const rows = computed(() => props.choices ? filtered.value.slice((page.value - 1) * 20, page.value * 20) :
  (result.value?.items || []).map(item => ({...item, icon: props.kind === "special" ? item.id - 1 : undefined})));
const total = computed(() => props.choices ? filtered.value.length : result.value?.total || 0);
const more = computed(() => props.choices ? page.value * 20 < total.value : result.value?.more);
watch(query, () => { page.value = 1; result.value = selected.value = null; });
async function load(number) {
  if (busy.value) return;
  page.value = number;
  error.value = "";
  selected.value = result.value = null;
  if (props.choices) return;
  busy.value = true;
  try {
    const params = new URLSearchParams({kind: props.portraitOnly ? "portrait" : props.kind, q: query.value.trim(), page: number});
    result.value = await admin.request(`/admin/api/resources?${params}`);
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
async function open() {
  opened.value = true;
  query.value = "";
  await nextTick();
  if (!dialog.value) return;
  dialog.value.showModal();
  load(1);
}
function choose(item) {
  if (props.disabled || item.selectable === false) return;
  emit("choose", props.choices ? valueOf(item) : String(item.id));
  dialog.value.close();
}
</script>

<template>
  <div class="resource-picker">
    <slot />
    <button type="button" class="btn btn-outline-secondary resource-trigger" :disabled="disabled || busy"
      :aria-label="'选择' + title" :data-value="value" aria-haspopup="dialog" @click="open">
      <ResourceCard v-if="current" :kind="kind" :entry="current" />
      <span v-else>{{ title }}{{ value != null && value !== "" ? " #" + value : "" }}</span>
      <span class="small ms-auto">选择</span>
    </button>
    <dialog v-if="opened" ref="dialog" class="resource-dialog shadow" :aria-label="title" @close="opened = false; result = selected = null">
      <div class="resource-heading d-flex align-items-center gap-2">
        <strong>{{ title }}</strong>
        <button class="btn btn-outline-secondary ms-auto flex-shrink-0" type="button" aria-label="关闭" @click="dialog.close()">
          <span aria-hidden="true">×</span> 关闭
        </button>
      </div>
      <div class="input-group mb-2">
        <input v-model="query" class="form-control" type="search" autofocus :maxlength="choices ? 100 : 10"
          :placeholder="choices ? '搜索 ID、名称或说明' : '输入编号'" :disabled="busy"
          :aria-label="'搜索' + title" @keydown.enter.stop.prevent="load(1)">
        <button v-if="!choices" class="btn btn-outline-primary" type="button" :disabled="busy" @click="load(1)">搜索</button>
      </div>
      <div class="d-flex align-items-center gap-2 mb-2">
        <span class="small me-auto"><StateIcon v-if="busy" label="读取中…" icon="busy" /><template v-else>共 {{ total }} 项 · 第 {{ page }} 页</template></span>
        <button type="button" class="btn btn-outline-secondary" :disabled="busy || page === 1" @click="load(page - 1)">上一页</button>
        <button type="button" class="btn btn-outline-secondary" :disabled="busy || !more" @click="load(page + 1)">下一页</button>
      </div>
      <p v-if="error" class="text-danger" role="alert">{{ error }}</p>
      <div v-if="choices || result" :key="page" class="resource-grid">
        <p v-if="!rows.length" class="small text-secondary">没有可用记录</p>
        <button v-for="item in rows" :key="valueOf(item)" type="button" class="btn btn-outline-secondary"
          :data-choice="valueOf(item)" :disabled="disabled || (!!choices && item.selectable === false)"
          :aria-pressed="String(choices ? value : selected?.id) === String(valueOf(item))"
          @click="choices ? choose(item) : selected = item">
          <ResourceCard :kind="kind" :entry="item" />
          <small v-if="item.selectable === false"><StateIcon :label="choices ? '不可选' : '仅预览'" /></small>
        </button>
      </div>
      <div v-if="selected" class="d-flex align-items-center gap-2 mt-2">
        <PreviewImage v-for="image in selected.images" :key="image" :src="modelImage(selected.id, image)"
          :alt="image === 'portrait' ? '立绘' : '头像'" />
        <button type="button" class="btn btn-primary ms-auto" :disabled="!selected.selectable" @click="choose(selected)">
          使用 {{ selected.id }}
        </button>
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.resource-trigger { width: 100%; display: flex; align-items: center; gap: .35rem; padding: .25rem .45rem; justify-content: space-between; }
.resource-dialog { width: min(48rem, 94vw); max-height: 90dvh; padding: 0 .75rem .75rem; border: 1px solid var(--bs-border-color); border-radius: .6rem; }
.resource-heading { position: sticky; top: 0; z-index: 5; padding: .6rem 0; background: var(--bs-body-bg); }
.resource-dialog::backdrop { background: #17213666; }
.resource-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(10.75rem,100%),1fr)); gap: .35rem; overflow: auto; max-height: 48dvh; }
.resource-grid button { min-width: 0; min-height: 2.75rem; padding: .25rem .4rem; font-size: .8125rem; line-height: 1.25; text-align: left; }
.resource-grid button[aria-pressed=true] { background: var(--bs-primary-bg-subtle); color: var(--bs-primary-text-emphasis); border-color: var(--bs-primary); }
.resource-dialog :deep(.preview-image) { max-height: 6rem; max-width: 7rem; object-fit: contain; }
</style>
