<script setup>
defineProps({
  form: { type: Object, required: true },
  data: { type: Object, required: true },
});
const emit = defineEmits(["stage"]);
</script>

<template>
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
    <p class="form-hint">配招采用测试兼容规则。</p>
  </fieldset>
</template>
