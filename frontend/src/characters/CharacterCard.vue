<script setup>
import { api } from "./api.js";
import AttributeIcon from "./AttributeIcon.vue";
import PreviewImage from "./PreviewImage.vue";

defineProps({
  character: { type: Object, required: true },
  attributeLabel: { type: String, required: true },
  selected: Boolean,
  active: Boolean,
});
const emit = defineEmits(["select", "open"]);
</script>

<template>
  <article class="character-card card" :class="{ 'character-card-selected': selected, 'character-card-active': active }">
    <div class="card-body p-2 d-flex align-items-center gap-3">
      <input class="form-check-input flex-shrink-0 mt-0" type="checkbox" :checked="selected"
        :aria-label="`选择 ${character.id} ${character.name}`" @change="emit('select', $event.target.checked)">
      <div class="character-thumb flex-shrink-0">
        <PreviewImage :src="`${api.characters}/${character.id}/avatar`" :alt="`${character.name} 小头像`" compact />
      </div>
      <div class="flex-grow-1 min-w-0">
        <div class="d-flex flex-wrap gap-1 mb-1">
          <span class="badge text-bg-secondary">ID {{ character.id }}</span>
          <span class="badge text-bg-light border">{{ character.star_level }}星</span>
          <span class="badge text-bg-light border">星级 ID {{ character.rarity }}</span>
          <span v-if="!character.collection_visible" class="badge text-bg-warning">图鉴隐藏</span>
        </div>
        <button class="btn btn-link p-0 text-start character-name" type="button"
          :aria-label="`编辑武将 ${character.id} ${character.name}`" :aria-pressed="active" @click="emit('open')">
          {{ character.name }}
        </button>
        <p class="small text-body-secondary mb-0 character-meta">
          <span>图鉴 {{ character.collection_no }}</span>
          <span aria-hidden="true">·</span>
          <AttributeIcon :attribute="character.attribute" :label="attributeLabel" />
        </p>
      </div>
    </div>
  </article>
</template>
