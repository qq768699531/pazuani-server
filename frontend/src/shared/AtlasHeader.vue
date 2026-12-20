<script setup>
defineProps({title: String, total: Number, unit: String, headingId: String});
</script>

<template>
  <header class="d-flex align-items-center flex-wrap gap-2 mb-2">
    <h2 :id="headingId" class="h5 mb-0">{{ title }}</h2>
    <span class="badge text-bg-secondary me-auto" aria-live="polite"><span class="visually-hidden">共 </span>{{ total }}<span class="visually-hidden"> 个{{ unit }}</span></span>
    <slot name="filters" />
    <div v-if="$slots.default" class="atlas-actions d-flex flex-wrap gap-1" role="group" :aria-label="title + '操作'">
      <slot />
    </div>
  </header>
</template>
