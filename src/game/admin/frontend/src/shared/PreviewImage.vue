<script setup>
import StateIcon from "./StateIcon.vue";
import { computed, ref, watch, onBeforeUnmount } from "vue";
import { imageURL } from "./imageVersions.js";
const props = defineProps({ src: { type: String, default: "" }, alt: { type: String, required: true }, title: { type: String, default: "" }, compact: Boolean });
const reason = ref("");
const url = computed(() => imageURL(props.src));
const messages = {
  resource_root_missing: "资源目录或资源清单未配置；请检查 runtime/resource 和两份 AssetList 清单。",
  resource_missing: "角色模型 ID 无效，无法查找素材。",
  resource_not_registered: "资源清单未登记该模型的对应图片；不会使用其他图片替代。",
  resource_disabled: "资源清单中的该模型图片未启用。",
  resource_file_missing: "清单中登记的模型图片文件缺失或路径不安全；请检查 runtime/resource。",
  metadata_missing: "type-7 缺少配套文件 runtime/resource/il2cpp/Metadata/global-metadata.dat 或 runtime/preview-global-metadata.dat。",
  metadata_mismatch: "type-7 metadata 版本不匹配；请提供匹配的原版 global-metadata.dat。",
  atlas_missing: "缺少 UI_common_2 图集或 prefab；请检查 runtime/resource/GameObject/UI_common_2.prefab 和 runtime/resource/Texture2D/UI_common_2.png。",
  atlas_invalid: "图集版本不匹配或解码失败；请检查原版图集和 prefab。",
  decode_failed: "角色素材解码失败；请检查素材和匹配的 metadata。",
  decode_limit_exceeded: "角色素材解码超时，已停止以保护服务；请检查素材。",
  decode_guard_unavailable: "无法启用预览解码内存保护；请检查操作系统限制并重启服务。",
  dependency_missing: "预览依赖不可用；请按服务说明安装 requirements.txt 并重启服务。",
};
let request;
watch(url, () => {
  request?.abort();
  reason.value = "";
});
onBeforeUnmount(() => request?.abort());
async function failed(event) {
  const src = event.currentTarget.getAttribute("src");
  if (src !== url.value) return;
  reason.value = "预览加载失败；请检查服务及网络。";
  request?.abort();
  const controller = new AbortController();
  request = controller;
  try {
    const response = await fetch(src, { signal: controller.signal });
    if (response.ok) return;
    const data = await response.json();
    if (!controller.signal.aborted && url.value === src)
      reason.value = messages[data.reason_code] || "预览加载失败；请检查服务及网络。";
  } catch (error) {
    if (!controller.signal.aborted) reason.value = "预览加载失败；请检查服务及网络。";
  }
}
</script>
<template>
  <img v-if="url && !reason" :key="url" class="preview-image" :src="url" :alt="alt" :title="title || undefined" @error="failed">
  <span v-else class="preview-fallback"
    :title="src && reason && compact ? reason : (title || undefined)"
    :aria-label="reason ? `${alt}：${reason}` : undefined">
    <StateIcon v-if="src && compact" label="缺图" :title="reason" />
    <template v-else>{{ src ? reason : "没有可预览的必杀类型。" }}</template>
  </span>
</template>
