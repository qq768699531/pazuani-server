<script setup>
import { computed } from "vue";
import { api } from "./api.js";
import { attributeIndex, attributeName } from "./attributes.js";
import PreviewImage from "../shared/PreviewImage.vue";

const props = defineProps({
  attribute: { type: [Number, String], required: true },
  label: { type: String, default: "" },
});
const index = computed(() => attributeIndex(props.attribute));
const name = computed(() => props.label || attributeName(props.attribute));
const accessible = computed(() => index.value === null ? `未知属性 ${name.value}` : `属性 ${name.value}`);
</script>

<template>
  <span class="attribute-icon">
    <PreviewImage v-if="index !== null" :src="`${api.attributeIcons}/${index}`" :alt="accessible"
      :title="accessible" compact />
    <span v-else class="preview-fallback" :title="accessible">{{ accessible }}</span>
  </span>
</template>
