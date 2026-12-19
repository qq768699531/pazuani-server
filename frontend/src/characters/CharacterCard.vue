<script setup>
import { api } from "./api.js";
import AttributeIcon from "./AttributeIcon.vue";
import PreviewImage from "./PreviewImage.vue";

defineProps({
  character: { type: Object, required: true },
  attributeLabel: { type: String, required: true },
  active: Boolean,
});
const emit = defineEmits(["open"]);
</script>

<template>
  <tr class="character-card" :class="{ 'table-primary': active }" @click="emit('open')">
    <td class="text-secondary small">{{ character.id }}</td>
    <td>
      <button class="atlas-choice d-flex align-items-center gap-2" type="button"
        :aria-label="`编辑武将 ${character.id} ${character.name}`" :aria-pressed="active">
        <PreviewImage :src="`${api.characters}/${character.id}/avatar`" alt="" compact loading="lazy" />
        <span>{{ character.name }}
          <small v-if="!character.collection_visible" class="d-block text-warning-emphasis">图鉴隐藏</small>
        </span>
      </button>
    </td>
    <td class="text-end small">{{ character.collection_no }}</td>
    <td>
      <span class="character-meta d-flex align-items-center justify-content-end gap-1 small text-nowrap">
        <AttributeIcon :attribute="character.attribute" :label="attributeLabel" />
        {{ character.star_level }}星
      </span>
    </td>
  </tr>
</template>
