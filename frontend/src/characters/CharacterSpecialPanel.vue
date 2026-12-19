<script setup>
import { api } from "./api.js";
import PreviewImage from "./PreviewImage.vue";

defineProps({
  form: { type: Object, required: true },
  data: { type: Object, required: true },
});
const emit = defineEmits(["stage"]);
</script>

<template>
  <fieldset class="choice-group">
    <legend>必杀类型</legend>
    <div class="special-type-grid">
      <label v-for="index in data.special_types" :key="index" class="special-choice">
        <input v-model="form.em_geo" type="radio" class="visually-hidden" name="special" :value="index + 1" @change="emit('stage')">
        <PreviewImage :src="`${api.specialTypes}/${index}/icon?attribute=${form.attribute}`" :alt="`类型 ${index} 图标`" compact />
        <span>{{ data.special_rules?.[index]?.name || `类型 ${index}` }}</span>
      </label>
    </div>
    <div v-if="data.special_rules?.[form.em_geo - 1]" class="form-hint mt-2">
      基础倍率 ×{{ data.special_rules[form.em_geo - 1].rate }} · 属性编号
      {{ data.special_rules[form.em_geo - 1].ids[form.attribute] }} · 网络值 {{ form.em_geo }}
    </div>
  </fieldset>

  <fieldset class="choice-group">
    <legend>必杀参数与加护</legend>
    <div class="row g-3">
      <label class="col-12 col-md-6">必杀属性参数
        <input v-model="form.em_spattribute" class="form-control" type="number" min="-2147483648" max="2147483647" required @input="emit('stage')">
      </label>
      <label class="col-12 col-md-6">必杀图标参数
        <input v-model="form.em_spaticonid" class="form-control" type="number" min="-2147483648" max="2147483647" required @input="emit('stage')">
      </label>
      <label class="col-12 col-md-6">必杀特效参数
        <input v-model="form.em_spateffectid" class="form-control" type="number" min="-2147483648" max="2147483647" required @input="emit('stage')">
      </label>
      <label class="col-12 col-md-6">加护槽上限
        <input v-model="form.grace_max" class="form-control" type="number" min="0" max="2147483647" placeholder="未配置" @input="emit('stage')">
      </label>
    </div>
    <p class="form-hint mb-0">测试兼容配置。加护槽留空或填 0 均不开放，正数为上限。</p>
  </fieldset>
</template>
