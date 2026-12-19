<script setup>
import { inject, nextTick, ref, watch } from "vue";
const props = defineProps({prefix: String, label: String, page: Number, pages: Number, busy: Boolean, load: Function});
const admin = inject("admin");
const pageInput = ref(""), jumpMessage = ref(""), jumpError = ref(false), jumpTone = ref("secondary");
function reset() {
  clearJumpMessage();
  pageInput.value = "";
}
watch(() => props.page, reset);
defineExpose({ reset });

function setJumpMessage(text, tone = "danger") {
  jumpMessage.value = text;
  jumpTone.value = tone;
  jumpError.value = tone === "danger";
}
function clearJumpMessage() {
  jumpMessage.value = "";
  jumpTone.value = "body-secondary";
  jumpError.value = false;
}
function goToPage(target) {
  if (props.busy) return;
  const next = Math.max(1, Math.min(props.pages, target));
  if (next === props.page) return;
  clearJumpMessage();
  pageInput.value = "";
  return admin.navigate(() => props.load(next));
}
function jumpToPage() {
  if (props.busy) return;
  const raw = String(pageInput.value).trim();
  if (!raw) { setJumpMessage("请输入要跳转的页码"); return; }
  if (!/^\d+$/.test(raw) || Number(raw) < 1) { setJumpMessage("页码必须是正整数"); return; }
  if (!Number.isSafeInteger(Number(raw)) || Number(raw) > props.pages) {
    setJumpMessage(`页码超出范围，请输入 1–${props.pages} 之间的页码`);
    return;
  }
  const target = Number(raw);
  if (target === props.page) {
    setJumpMessage(`当前已在第 ${target} 页`, "body-secondary");
    return;
  }
  clearJumpMessage();
  return admin.navigate(async () => {
    if (props.busy) return;
    if (target > props.pages) {
      setJumpMessage(`页码超出范围，请输入 1–${props.pages} 之间的页码`);
      return;
    }
    if (target === props.page) {
      setJumpMessage(`当前已在第 ${target} 页`, "body-secondary");
      return;
    }
    await props.load(target);
    await nextTick();
    if (props.page === target) {
      pageInput.value = "";
      setJumpMessage(`已跳转到第 ${target} 页`, "success");
    }
  });
}
</script>

<template>
  <div class="paging" :aria-label="label + '列表分页'">
    <div class="btn-group btn-group-sm" role="group" aria-label="分页操作">
      <button class="btn btn-outline-secondary" type="button" :disabled="busy || page <= 1" @click="goToPage(1)">首页</button>
      <button class="btn btn-outline-secondary" type="button" :disabled="busy || page <= 1" @click="goToPage(page - 1)">上一页</button>
      <button class="btn btn-outline-secondary" type="button" :disabled="busy || page >= pages" @click="goToPage(page + 1)">下一页</button>
      <button class="btn btn-outline-secondary" type="button" :disabled="busy || page >= pages" @click="goToPage(pages)">末页</button>
    </div>
    <span class="small text-secondary">第 {{ page }} / {{ pages }} 页</span>
    <form class="page-jump" aria-label="跳转页码" @submit.prevent="jumpToPage">
      <input :id="prefix + '-page-input'" v-model="pageInput" class="form-control form-control-sm" inputmode="numeric"
        aria-label="页码" autocomplete="off" placeholder="页码" :aria-invalid="jumpError"
        :aria-describedby="prefix + '-page-feedback'" :disabled="busy" @input="clearJumpMessage">
      <button class="btn btn-sm btn-outline-primary" type="submit" :disabled="busy" @click.prevent="jumpToPage">跳转</button>
    </form>
  </div>
  <p :id="prefix + '-page-feedback'" class="small mt-1 mb-0" :class="`text-${jumpTone}`"
    :role="jumpError ? 'alert' : 'status'" aria-live="polite">{{ jumpMessage }}</p>
</template>
