<script setup>
import { computed } from "vue";
import PreviewImage from "./PreviewImage.vue";
import { modelImage, specialIcon } from "./resources.js";

const props = defineProps({kind: {type: String, required: true}, entry: {type: Object, required: true},
  compact: Boolean});
const labels = {filter: "选项", pool: "卡池", character: "武将", skill: "技能", effect: "技能效果", special: "必杀", model: "模型", item: "道具", story: "剧情"};
const image = computed(() => {
  const {id, images, icon, attribute, image} = props.entry;
  if (image != null) return image;
  if (props.kind === "character" && Number(id) > 0) return `/admin/api/characters/${id}/avatar`;
  if (props.kind === "special" && icon >= 0) return specialIcon(icon, attribute);
  if (props.kind === "model" && images?.length)
    return modelImage(id, images.includes("avatar") ? "avatar" : "portrait");
  return "";
});
const label = computed(() => props.entry.name || labels[props.kind]);
const detail = computed(() => props.entry.detail || props.entry.description);
</script>

<template>
  <span class="resource-card" :data-kind="kind" :title="[label, detail].filter(Boolean).join(' · ')">
    <PreviewImage v-if="image" :src="image" compact alt="" loading="lazy" />
    <span class="resource-copy">
      <span class="resource-name">{{ label }}</span>
      <small v-if="!compact && entry.id != null" class="resource-id">{{ labels[kind] }} #{{ entry.id }}</small>
      <small v-if="detail" class="resource-note">{{ detail }}</small>
    </span>
  </span>
</template>

<style scoped>
.resource-card { display: inline-flex; gap: .35rem; line-height: 1.25; align-items: center; text-align: left; max-width: 100%; min-width: 0; vertical-align: middle; }
.resource-card :deep(img) { width: 1.875rem; height: 1.875rem; flex: none; object-fit: contain; }
.resource-copy { min-width: 0; display: block; }
.resource-name, .resource-note { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.resource-id, .resource-note { font-size: .75rem; opacity: .8; }
</style>
