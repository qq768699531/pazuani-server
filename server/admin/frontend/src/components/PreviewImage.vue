<script setup>
import { ref, watch, onBeforeUnmount } from "vue";
const props = defineProps({ src: { type: String, default: "" }, alt: { type: String, required: true } });
const reason = ref("");
const messages = {
  resource_root_missing: "未配置资源根和清单；请参阅服务说明。",
  resource_missing: "该素材未登记或文件缺失；请检查资源清单及资源根。",
  metadata_missing: "角色 metadata 缺失；请配置 runtime/preview-metadata-path.txt 并重启服务。",
  metadata_mismatch: "角色 metadata 版本不匹配；请配置匹配的原版 metadata 并重启服务。",
  atlas_missing: "必杀图集或 prefab 缺失；请配置 runtime/preview-unity-assets-root.txt 并重启服务。",
  atlas_invalid: "必杀图集版本不匹配或解码失败；请检查原版图集和 prefab。",
  decode_failed: "角色素材解码失败；请检查素材和匹配的 metadata。",
  dependency_missing: "预览依赖不可用；请按服务说明安装 server/requirements.txt 并重启服务。",
};
let request;
watch(() => props.src, () => {
  request?.abort();
  reason.value = "";
});
onBeforeUnmount(() => request?.abort());
async function failed(event) {
  const src = event.currentTarget.getAttribute("src");
  if (src !== props.src) return;
  reason.value = "预览加载失败；请检查服务及网络。";
  request?.abort();
  const controller = new AbortController();
  request = controller;
  try {
    const response = await fetch(src, { signal: controller.signal });
    if (response.ok) return;
    const data = await response.json();
    if (!controller.signal.aborted && props.src === src)
      reason.value = messages[data.reason_code] || "预览加载失败；请检查服务及网络。";
  } catch (error) {
    if (!controller.signal.aborted) reason.value = "预览加载失败；请检查服务及网络。";
  }
}
</script>
<template>
  <img v-if="src && !reason" :key="src" :src="src" :alt="alt" @error="failed">
  <span v-else>{{ src ? reason : "没有可预览的必杀类型。" }}</span>
</template>
