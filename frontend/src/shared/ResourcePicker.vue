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
  <fieldset :disabled="disabled || busy">
    <legend>{{ kind === "model" ? "模型资源" : "必杀图标（按属性 0 预览）" }}</legend>
    <label>ID / 网络值 <input v-model="query" inputmode="numeric" maxlength="10" @keydown.enter.prevent="load(1)"></label>
    <button type="button" @click="load(1)">浏览资源</button>
    <span v-if="busy">读取中…</span>
    <span v-if="error" role="alert">{{ error }}</span>
    <template v-if="result">
      <p>共 {{ result.total }} 项 · 第 {{ page }} 页</p>
      <button type="button" :disabled="page === 1" @click="load(page - 1)">上一页</button>
      <button type="button" :disabled="!result.more" @click="load(page + 1)">下一页</button>
      <div>
        <button v-for="item in result.items" :key="item.id" type="button"
          :aria-pressed="selected?.id === item.id" @click="selected = item">
          {{ item.id }}{{ item.selectable ? "" : "（仅预览）" }}
        </button>
      </div>
      <template v-if="selected">
        <div class="previews">
          <PreviewImage v-if="kind === 'special'" :src="`/admin/api/special-types/${selected.id - 1}/icon?attribute=0`"
            :alt="`必杀类型 ${selected.id - 1}`" />
          <span v-else-if="!selected.images.length">清单中无可用图片</span>
          <PreviewImage v-for="image in selected.images" :key="image"
            :src="`/admin/api/resources/model/${selected.id}/${image}`" :alt="image === 'portrait' ? '立绘' : '头像'" />
        </div>
        <button type="button" :disabled="!selected.selectable" @click="emit('choose', String(selected.id))">
          使用 {{ selected.id }}
        </button>
      </template>
    </template>
  </fieldset>
</template>
