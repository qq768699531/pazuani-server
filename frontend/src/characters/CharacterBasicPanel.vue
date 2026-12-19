<script setup>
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
  <div class="row g-3">
    <label class="col-12 col-md-6">图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <label v-if="creating" class="col-12 col-md-6">模型 ID
      <input v-model="form.model_id" class="form-control" type="number" min="1" max="2147483647" required>
    </label>
    <label class="col-12 col-md-6">名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <label class="col-12 col-md-6">星级
      <select v-model="form.star_id" class="form-select" @change="emit('stage')">
        <option v-for="star in data.stars" :key="star.star_id" :value="star.star_id">{{ star.star_level }}星</option>
      </select>
    </label>
  </div>

  <fieldset class="choice-group">
    <legend>属性</legend>
    <div class="d-flex flex-wrap align-items-center gap-2">
      <label v-for="(name, index) in attributes" :key="index" class="choice attribute-choice" :title="name">
        <input v-model="form.attribute" type="radio" name="attribute" :value="index" :aria-label="name" @change="emit('stage')">
        <AttributeIcon :attribute="index" :label="name" />
      </label>
    </div>
  </fieldset>
</template>
