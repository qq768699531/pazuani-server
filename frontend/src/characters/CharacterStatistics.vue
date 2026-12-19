<script setup>
import { computed } from "vue";
import estimates from "../../../backend/account/growth_estimates.json";
import fc2 from "../../../backend/account/fc2.json";
import { api } from "./api.js";
import { useCharacterValues } from "./useCharacterValues.js";

const props = defineProps({model: Number, name: String, number: [String, Number], id: {type: Number, required: true}, values: {type: Object, required: true},
  revision: {type: String, required: true}});
const {form, stage} = useCharacterValues(props, "character-statistics", api.characterStatistics);
const pairs = [
  ["em_hp", "hp", "maxHp", "生命"], ["em_at", "attack", "maxAttack", "攻击"],
  ["em_re", "recovery", "maxRecovery", "回复"],
];
const invalid = computed(() => pairs.filter(([prefix]) => {
  const [low, high] = ["mini", "max"].map(end => form.value[prefix + end]);
  return /^-?\d+$/.test(low) && /^-?\d+$/.test(high) && (BigInt(low) < 0n || BigInt(low) > BigInt(high));
}).map(([, , , label]) => label));
const notes = computed(() => {
  const estimate = estimates[props.model];
  const card = fc2.find(row => !row.ambiguous && row.number === Number(props.number) &&
    (row.model == null || row.model === props.model));
  const result = [];
  for (const [prefix, start, end, label] of pairs) {
    const low = Number(form.value[prefix + "mini"]), high = Number(form.value[prefix + "max"]);
    if (estimate && [props.name, card?.alias].includes(estimate.name) &&
        (estimate.values[start] === low || estimate.values[end] === high)) {
      result.push((estimate.values[start] === low ? "初始" : "最大") + label + "按同组倍率中位数推定");
    } else if (card && low === high && (card[start] === low && card[end] == null || card[end] === high && card[start] == null)) {
      result.push((card[end] == null ? "最大" : "初始") + label + "缺资料，暂取已知值");
    }
  }
  return result;
});
const fields = [
  ["em_hpmini", "初始生命"], ["em_hpmax", "最大生命"], ["em_hprate", "生命成长率"],
  ["em_atmini", "初始攻击"], ["em_atmax", "最大攻击"], ["em_atrate", "攻击成长率"],
  ["em_remini", "初始回复"], ["em_remax", "最大回复"], ["em_rerate", "回复成长率"],
  ["em_maxlv", "等级上限"], ["em_defrate", "防御率"], ["cost", "编队 Cost"],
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
    <p v-if="invalid.length" class="text-danger" role="alert">{{ invalid.join("、") }}的初始值应在 0 和最大值之间。</p>
    <p v-if="notes.length" class="form-hint text-warning-emphasis">测试兼容 · {{ notes.join("，") }}。</p>
    <p class="form-hint">修改上限不会重算已有实例的等级和经验。Cost 为 100 时按星级 × 4 换算。</p>
  </fieldset>
</template>
