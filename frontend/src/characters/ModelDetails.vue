<script setup>
import StateIcon from "../shared/StateIcon.vue";
import ResourceCard from "../shared/ResourceCard.vue";
import { computed } from "vue";
import PreviewImage from "../shared/PreviewImage.vue";
import { modelImage } from "../shared/resources.js";

const props = defineProps({model: {type: Object, required: true}, busy: Boolean});
const emit = defineEmits(["open"]);
const associations = computed(() => [
  ...props.model.links,
  ...props.model.characters.map(row => ({
    ...row, usage: row.playable ? "基础模型" : "资源不完整",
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
  <p v-if="model.generated_avatar" class="small text-secondary">小头像由同模型立绘补制，仅用于测试兼容。</p>
  <h3>关联记录</h3>
  <div v-if="associations.length" class="d-flex flex-wrap gap-2" role="group" aria-label="关联记录">
    <button v-for="row in associations" :key="row.id + row.usage" type="button"
      class="btn btn-sm btn-outline-primary text-start" :disabled="busy || !row.playable"
      @click="emit('open', 'characters', row.id)">
      <ResourceCard kind="character" :entry="{id: row.id, name: row.name, detail: row.usage === '资源不完整' ? '' : row.usage, image: row.playable ? undefined : ''}" />
      <StateIcon v-if="row.usage === '资源不完整'" label="资源不完整" />
    </button>
  </div>
  <p v-else class="text-body-secondary">暂无关联</p>
</template>
