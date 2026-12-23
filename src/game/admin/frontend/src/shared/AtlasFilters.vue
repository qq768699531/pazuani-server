<script setup>
import StateIcon from "./StateIcon.vue";
import ResourcePicker from "./ResourcePicker.vue";
import { computed, nextTick, ref } from "vue";

const props = defineProps({ fields: Object, options: Object, busy: Boolean, placeholder: String });
const emit = defineEmits(["apply"]);
const dialog = ref(null), draft = ref(null);
const filters = computed(() => Object.entries(props.fields).filter(([, field]) => field.choices || field.number));
const filtered = computed(() => Object.keys(props.options).some(key => key !== "sort" && key !== "desc"));

async function open() {
  draft.value = {...props.options};
  await nextTick();
  dialog.value?.showModal();
}
function resourceChoices(field) {
  return [{name: "全部", value: ""}, ...Object.entries(field.choices).map(([id, name]) => ({
    id, name, icon: field.resource === "special" ? Number(id) - 1 : undefined,
    image: field.images?.[id],
  }))];
}
function reversed(key) {
  const low = draft.value[key + "_min"], high = draft.value[key + "_max"];
  return low != null && low !== "" && high != null && high !== "" && Number(low) > Number(high);
}
function apply() {
  if (filters.value.some(([key]) => reversed(key))) return;
  const next = {...draft.value};
  for (const key of Object.keys(next)) {
    const value = String(next[key]).trim();
    if (value) next[key] = value;
    else delete next[key];
  }
  dialog.value.close();
  emit("apply", next);
}
</script>

<template>
  <button type="button" class="btn btn-sm" :disabled="busy"
    :class="filtered ? 'btn-primary' : 'btn-outline-secondary'"
    aria-haspopup="dialog" aria-label="筛选" title="筛选" @click="open">
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M1.5 2h13L9.5 8v5l-3 1V8Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>
    </svg>
  </button>
  <Teleport to="body">
    <dialog v-if="draft" ref="dialog" class="atlas-filters shadow" aria-label="筛选条件" @close="draft = null">
      <form @submit.prevent="apply">
        <div class="d-flex align-items-center justify-content-between mb-3">
          <h2 class="h5 mb-0">筛选条件</h2>
          <button type="button" class="btn-close" aria-label="关闭" @click="dialog.close()"></button>
        </div>
        <label>关键词
          <input v-model="draft.search" name="search" autofocus :placeholder="placeholder" maxlength="100">
        </label>
        <p v-if="filters.some(([, field]) => field.number)" class="small text-body-secondary mb-0">
          范围包含两端，留空表示不限。精确匹配时两端填写相同数字。
        </p>
        <template v-for="[key, field] in filters" :key="key">
          <fieldset v-if="field.number" class="mt-3 mb-0">
            <legend class="small mb-1">{{ field.label }}</legend>
            <div class="d-flex align-items-center gap-2">
              <input v-model="draft[key + '_min']" :name="key + '_min'" type="number" min="0" max="2147483647"
                class="form-control" :aria-label="field.label + '最小值'" :aria-invalid="reversed(key)" placeholder="最小值">
              <span class="text-body-secondary">至</span>
              <input v-model="draft[key + '_max']" :name="key + '_max'" type="number" min="0" max="2147483647"
                class="form-control" :aria-label="field.label + '最大值'" :aria-invalid="reversed(key)" placeholder="最大值">
            </div>
            <small v-if="reversed(key)" role="alert" class="text-danger">最小值不能大于最大值</small>
          </fieldset>
          <div v-else-if="field.resource" class="mt-3">
            {{ field.label }}
            <ResourcePicker :kind="field.resource" :label="field.label" :value="draft[key] ?? ''"
              :choices="resourceChoices(field)" @choose="draft[key] = $event" />
          </div>
          <div v-else-if="field.icons" role="group" :aria-label="field.label" class="mt-3 d-flex align-items-center gap-2 flex-wrap">
            {{ field.label }}
            <StateIcon v-for="(text, value) in field.choices" :key="value" :label="text"
              :name="key" :value="value" :pressed="draft[key] === value"
              @click="draft[key] = draft[key] === value ? '' : value" />
          </div>
          <div v-else class="mt-3 d-flex gap-1 flex-wrap align-items-center" role="group" :aria-label="field.label">
            {{ field.label }}
            <ResourcePicker v-if="Object.keys(field.choices).length > 20" kind="filter" :label="field.label"
              :choices="resourceChoices(field)" :value="draft[key] ?? ''" @choose="draft[key] = $event" />
            <template v-else>
              <button v-for="(text, value) in {'': '全部', ...field.choices}" :key="value"
                type="button" class="btn btn-outline-secondary" :name="key" :value="value"
                :class="{active: String(draft[key] ?? '') === value}" :aria-pressed="String(draft[key] ?? '') === value"
                @click="draft[key] = value">{{ text }}</button>
            </template>
          </div>
        </template>
        <div class="d-flex align-items-center gap-2 mt-4">
          <button type="button" class="btn btn-link me-auto px-0" :disabled="busy"
            @click="draft = {}; apply()">全部重置</button>
          <button type="button" class="btn btn-outline-secondary" @click="dialog.close()">取消</button>
          <button type="submit" class="btn btn-primary" :disabled="busy">应用</button>
        </div>
      </form>
    </dialog>
  </Teleport>
</template>
