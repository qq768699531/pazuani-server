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
  <div class="row g-3">
    <label class="col-12 col-md-6">图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <div class="col-12 col-md-6 d-flex align-items-end">
      <div class="form-check mb-2">
        <input id="collection-visible" v-model="form.collection_visible" class="form-check-input" type="checkbox" @change="emit('stage')">
        <label class="form-check-label" for="collection-visible">显示在图鉴中</label>
      </div>
    </div>
    <label class="col-12 col-md-6">名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <label class="col-12 col-md-6">星级
      <select v-model="form.rarity" class="form-select" @change="emit('stage')">
        <option v-for="star in data.stars" :key="star.rarity_id" :value="star.rarity_id">{{ star.star_level }}星（星级 ID {{ star.rarity_id }}）</option>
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

  <fieldset class="choice-group">
    <legend>普通技能</legend>
    <div class="row g-3">
      <label v-for="number in 4" :key="number" class="col-12 col-md-6">普通技能 {{ number }}
        <select v-model="form[`skill_${number}`]" class="form-select" @change="emit('stage')">
          <option v-for="choice in data.skill_choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">
            {{ choice.name }}（类型 {{ choice.type_index }}，记录 {{ choice.id }}）{{ choice.selectable ? '' : ' 不可选' }}
          </option>
        </select>
      </label>
    </div>
    <p class="form-hint">可选普通技能仅包含已配置的本地记录；角色配招并非原版映射。</p>
  </fieldset>
</template>
