<script setup>
import AttributeIcon from "./AttributeIcon.vue";

defineProps({
  form: { type: Object, required: true },
  data: { type: Object, required: true },
  attributes: { type: Array, required: true },
});
const emit = defineEmits(["stage"]);
</script>

<template>
  <div class="character-fields basic-fields">
    <label>图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <label>名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <div class="star-options d-flex gap-1 flex-wrap align-items-center" role="group" aria-label="星级">星级
      <button v-for="star in data.stars" :key="star.star_id" type="button" class="btn btn-outline-primary"
        :aria-pressed="form.star_id === star.star_id" :class="{active: form.star_id === star.star_id}"
        @click="form.star_id = star.star_id; emit('stage')">{{ star.star_level }}星</button>
    </div>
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
