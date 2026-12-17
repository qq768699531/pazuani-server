<script setup>
import { inject, ref } from "vue";
import PreviewImage from "../characters/PreviewImage.vue";

const props = defineProps({kind: {type: String, required: true}, disabled: Boolean});
const emit = defineEmits(["choose"]);
const admin = inject("admin");
const query = ref(""), page = ref(1), result = ref(null), selected = ref(null);
const busy = ref(false), error = ref("");
async function load(number) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  selected.value = result.value = null;
  try {
    const params = new URLSearchParams({kind: props.kind, q: query.value, page: number});
    result.value = await admin.request(`/admin/api/resources?${params}`);
    page.value = number;
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
</script>

<template>
  <fieldset class="choice-group" :disabled="disabled || busy">
    <legend>{{ kind === "model" ? "模型资源" : "必杀图标（按属性 0 预览）" }}</legend>
    <div class="row g-2 align-items-end">
      <label class="col-12 col-md-6">ID / 网络值
        <input v-model="query" class="form-control" inputmode="numeric" maxlength="10" @keydown.enter.prevent="load(1)">
      </label>
      <div class="col-12 col-md-6 mb-2">
        <button class="btn btn-outline-primary btn-sm" type="button" @click="load(1)">浏览资源</button>
        <span v-if="busy" class="ms-2 small text-body-secondary">读取中…</span>
        <span v-if="error" class="ms-2 small text-danger" role="alert">{{ error }}</span>
      </div>
    </div>
    <template v-if="result">
      <div class="d-flex flex-wrap align-items-center gap-2 my-2">
        <span class="small text-body-secondary">共 {{ result.total }} 项 · 第 {{ page }} 页</span>
        <div class="btn-group btn-group-sm" role="group" aria-label="资源分页">
          <button class="btn btn-outline-secondary" type="button" :disabled="page === 1" @click="load(page - 1)">上一页</button>
          <button class="btn btn-outline-secondary" type="button" :disabled="!result.more" @click="load(page + 1)">下一页</button>
        </div>
      </div>
      <div class="resource-choices">
        <button v-for="item in result.items" :key="item.id" class="btn btn-outline-secondary btn-sm" type="button"
          :aria-pressed="selected?.id === item.id" @click="selected = item">
          {{ item.id }}{{ item.selectable ? "" : "（仅预览）" }}
        </button>
      </div>
      <template v-if="selected">
        <div class="previews mt-2">
          <PreviewImage v-if="kind === 'special'" :src="`/admin/api/special-types/${selected.id - 1}/icon?attribute=0`"
            :alt="`必杀类型 ${selected.id - 1}`" />
          <span v-else-if="!selected.images.length">清单中无可用图片</span>
          <PreviewImage v-for="image in selected.images" :key="image"
            :src="`/admin/api/resources/model/${selected.id}/${image}`" :alt="image === 'portrait' ? '立绘' : '头像'" />
        </div>
        <button class="btn btn-primary btn-sm mt-2" type="button" :disabled="!selected.selectable" @click="emit('choose', String(selected.id))">
          使用 {{ selected.id }}
        </button>
      </template>
    </template>
  </fieldset>
</template>
