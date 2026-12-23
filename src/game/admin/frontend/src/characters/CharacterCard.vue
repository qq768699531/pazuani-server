<script setup>
import AttributeIcon from "./AttributeIcon.vue";
import ResourceCard from "../shared/ResourceCard.vue";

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
        <ResourceCard kind="character" :entry="character" compact />
      </button>
    </td>
    <td class="text-end small">{{ character.collection_no }}</td>
    <td class="character-meta text-end">
      <AttributeIcon :attribute="character.attribute" :label="attributeLabel" />
    </td>
    <td class="text-end small">{{ character.star_level }}星</td>
  </tr>
</template>
