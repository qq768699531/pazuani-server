<script setup>
import ResourcePicker from "../shared/ResourcePicker.vue";
import AttributeIcon from "./AttributeIcon.vue";

defineProps({
  creating: Boolean,
  form: { type: Object, required: true },
  data: { type: Object, required: true },
  attributes: { type: Array, required: true },
});
const emit = defineEmits(["stage"]);
</script>

<template>
  <div class="character-fields basic-fields" :class="{'new-fields': creating}">
    <label>图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <div v-if="creating">模型 ID
      <input v-model="form.model_id" class="form-control" type="number" min="1" max="2147483647" required>
      <ResourcePicker kind="model" @choose="form.model_id = Number($event)" />
    </div>
    <label>名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <label>星级
      <select v-model="form.star_id" class="form-select" @change="emit('stage')">
        <option v-for="star in data.stars" :key="star.star_id" :value="star.star_id">{{ star.star_level }}星</option>
      </select>
    </label>
  </div>

  <fieldset class="choice-group attribute-options">
    <legend>属性</legend>
    <div class="d-flex flex-wrap align-items-center gap-2">
      <label v-for="(name, index) in attributes" :key="index" class="choice attribute-choice" :title="name">
        <input v-model="form.attribute" type="radio" name="attribute" :value="index" :aria-label="name" @change="emit('stage')">
        <AttributeIcon :attribute="index" :label="name" />
      </label>
    </div>
  </fieldset>
</template>
