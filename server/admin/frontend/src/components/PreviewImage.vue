<script setup>
import { ref, watch } from "vue";
const props = defineProps({ src: { type: String, default: "" }, alt: { type: String, required: true } });
const failed = ref(false);
watch(() => props.src, () => { failed.value = false; });
</script>
<template>
  <img v-if="src && !failed" :src="src" :alt="alt" @error="failed = true">
  <span v-else>素材不可用</span>
</template>
