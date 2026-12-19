<script setup>
defineProps({
  form: { type: Object, required: true },
  choices: { type: Array, required: true },
});
const emit = defineEmits(["stage"]);
</script>

<template>
  <fieldset class="choice-group">
    <legend class="visually-hidden">技能槽</legend>
    <div class="character-fields skill-fields">
      <label v-for="number in 4" :key="number">{{ number === 1 ? "常时技能" : "觉醒技能 " + (number - 1) }}
        <select v-model="form[`skill_${number}`]" class="form-select" @change="emit('stage')">
          <option v-for="choice in choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">
            {{ choice.name || "未配置" }}（{{ choice.type_index == null ? "未启用" : "类型 " + choice.type_index }}，记录 {{ choice.id }}）
          </option>
        </select>
        <small class="text-body-secondary">{{ choices.find(choice =>
          choice.id === Number(form['skill_' + number]))?.description }}</small>
      </label>
    </div>
    <p class="form-hint mb-0">技能解锁等级在「成长数值」中设置。</p>
  </fieldset>
</template>
