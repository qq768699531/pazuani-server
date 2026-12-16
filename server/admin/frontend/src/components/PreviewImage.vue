<script setup>
import { ref, watch, onBeforeUnmount } from "vue";
const props = defineProps({ src: { type: String, default: "" }, alt: { type: String, required: true } });
const reason = ref("");
const messages = {
  resource_root_missing: "后台预览素材副本或登记清单缺失；请按服务说明部署素材副本并重启服务。",
  resource_missing: "后台副本中未登记或缺少该角色素材；请检查对应模型素材。",
  metadata_missing: "角色 metadata 缺失；请检查后台素材副本及可选路径配置。",
  metadata_mismatch: "角色 metadata 版本不匹配；请使用匹配的原版 metadata。",
  atlas_missing: "必杀图集或 prefab 缺失；请检查后台素材副本及可选路径配置。",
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
