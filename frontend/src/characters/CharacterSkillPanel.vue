<script setup>
import CharacterResearch from "./CharacterResearch.vue";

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
      <label v-for="number in 4" :key="number" class="col-12 col-md-6">{{ number === 1 ? "常时技能" : "觉醒技能 " + (number - 1) }}
        <select v-model="form[`skill_${number}`]" class="form-select" @change="emit('stage')">
          <option v-for="choice in data.skill_choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">
            {{ choice.name || "未配置" }}（{{ choice.type_index == null ? "未启用" : "类型 " + choice.type_index }}，记录 {{ choice.id }}）
          </option>
        </select>
        <small class="text-body-secondary">{{ data.skill_choices?.find(choice =>
          choice.id === Number(form['skill_' + number]))?.description }}</small>
      </label>
    </div>
    <p class="form-hint">属性出现率、属性生命、队长攻防、好友攻击、掉落、捕获与经验的未知倍率暂按每级 ±5% 拟合。未启用的技能只显示名称和说明。觉醒门槛在成长数值中设置，全部为 0 时仅常时技能生效。</p>
    <CharacterResearch :collection-no="data.collection_no" />
  </fieldset>
</template>
