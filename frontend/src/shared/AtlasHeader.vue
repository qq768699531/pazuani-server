<script setup>
defineProps({title: String, total: Number, unit: String, headingId: String, add: String, disabled: Boolean});
defineEmits(["create"]);
</script>

<template>
  <div class="d-flex align-items-center gap-2 mb-3">
    <h2 :id="headingId" class="mb-0">{{ title }}</h2>
    <span class="badge text-bg-secondary" aria-live="polite"><span class="visually-hidden">共 </span>{{ total }}<span class="visually-hidden"> 个{{ unit }}</span></span>
    <button v-if="add" class="btn btn-sm btn-primary ms-auto" :disabled="disabled" @click="$emit('create')">{{ add }}</button>
    <slot />
  </div>
</template>
