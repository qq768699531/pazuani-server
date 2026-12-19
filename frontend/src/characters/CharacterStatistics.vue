<script setup>
import { api } from "./api.js";
import { useCharacterValues } from "./useCharacterValues.js";

const props = defineProps({id: {type: Number, required: true}, values: {type: Object, required: true},
  revision: {type: String, required: true}});
const {form, stage} = useCharacterValues(props, "character-statistics", api.characterStatistics);
const fields = [
  ["em_hpmini", "初始生命"], ["em_hpmax", "最大生命"], ["em_hprate", "生命成长率"],
  ["em_atmini", "初始攻击"], ["em_atmax", "最大攻击"], ["em_atrate", "攻击成长率"],
  ["em_remini", "初始回复"], ["em_remax", "最大回复"], ["em_rerate", "回复成长率"],
  ["em_maxlv", "等级上限"], ["em_defrate", "防御率"], ["cost", "编队 Cost"],
  ["awake_skill_1", "觉醒技能 1 解锁等级"], ["awake_skill_2", "觉醒技能 2 解锁等级"],
  ["awake_skill_3", "觉醒技能 3 解锁等级"],
];
</script>

<template>
  <fieldset class="choice-group">
    <legend class="visually-hidden">成长数值</legend>
    <div class="character-fields">
      <label v-for="[key, label] in fields" :key="key" :title="key">{{ label }}
        <input v-model="form[key]" class="form-control" :inputmode="key.endsWith('rate') ? 'decimal' : 'numeric'" maxlength="64" required @input="stage">
      </label>
    </div>
    <p class="form-hint">修改上限不会重算已有实例的等级和经验。Cost 为 100 时按星级 × 4 换算。</p>
    <p class="form-hint">解锁等级按升序填写，未用的后续槽填 1000。全部填 0 可关闭觉醒技能。</p>
  </fieldset>
</template>
