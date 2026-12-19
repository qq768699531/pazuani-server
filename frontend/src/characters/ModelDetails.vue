<script setup>
import { computed } from "vue";
import PreviewImage from "../shared/PreviewImage.vue";
import { modelImage } from "../shared/resources.js";

const props = defineProps({model: {type: Object, required: true}, busy: Boolean});
const emit = defineEmits(["open"]);
const associations = computed(() => [
  ...props.model.links,
  ...props.model.characters.map(row => ({
    ...row, kind: "characters", usage: row.playable ? "基础模型" : "保留定义",
  })),
]);
</script>

<template>
  <h2>模型 #{{ model.id }}</h2>
  <div class="previews">
    <figure v-for="part in model.images" :key="part">
      <PreviewImage :src="modelImage(model.id, part)" :alt="part === 'portrait' ? '立绘' : '头像'" />
      <figcaption>{{ part === 'portrait' ? '立绘' : '头像' }}</figcaption>
    </figure>
  </div>
  <h3>关联记录</h3>
  <div v-if="associations.length" class="d-flex flex-wrap gap-2" role="group" aria-label="关联记录">
    <button v-for="row in associations" :key="row.kind + row.id + row.usage" type="button"
      class="btn btn-sm btn-outline-primary text-start" :disabled="busy || (row.kind === 'characters' && !row.playable)"
      @click="emit('open', row.kind, row.id)">
      {{ row.kind === 'monsters' ? '妖魔' : '武将' }} #{{ row.id }} {{ row.name }} · {{ row.usage }}
    </button>
  </div>
  <p v-else class="text-body-secondary">暂无关联</p>
</template>
