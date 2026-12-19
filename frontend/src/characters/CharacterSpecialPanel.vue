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
      <label v-for="index in data.special_types" :key="index" class="choice special-choice">
        <input v-model="form.em_geo" type="radio" name="special" :value="index + 1" @change="emit('stage')">
        <PreviewImage :src="`${api.specialTypes}/${index}/icon?attribute=${form.attribute}`" :alt="`类型 ${index} 图标`" compact />
        <span>{{ data.special_rules?.[index]?.name || `类型 ${index}` }}</span>
      </label>
    </div>
    <div v-if="data.special_rules?.[form.em_geo - 1]" class="d-flex align-items-center gap-3">
      <pre class="mb-0" aria-label="必杀消除图形">{{ data.special_rules[form.em_geo - 1].shape.join('\n').replaceAll('#', '■').replaceAll('.', '□') }}</pre>
      <div>总大将或助战以对应颜色消除实心格，发动全体攻击。
        <br>基础倍率 ×{{ data.special_rules[form.em_geo - 1].rate }} · 属性编号
        {{ data.special_rules[form.em_geo - 1].ids[form.attribute] }} · 网络值 {{ form.em_geo }}
      </div>
    </div>
    <p class="form-hint">图标按角色属性着色。以下必杀参数的原版含义及有效组合尚在核实，类型切换保留未修改的值；旧占位不代表原版配招。</p>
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
    <p class="form-hint">空值表示资格未知并暂不开放；0 为明确不开放，正数为允许开孔的上限。此配置不代表原版权限。</p>
    <p class="form-hint mb-0">其他觉醒参数的管理语义尚未核实，暂不可编辑。</p>
  </fieldset>
</template>
