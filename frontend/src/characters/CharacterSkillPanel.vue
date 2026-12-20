<script setup>
import { computed } from "vue";
import ResourcePicker from "../shared/ResourcePicker.vue";
const props = defineProps({
  form: { type: Object, required: true },
  choices: { type: Array, required: true },
});
const options = computed(() => props.choices.map(row => ({
  ...row, name: row.name || "未配置",
  detail: [row.type_index == null ? "未启用" : "类型 " + row.type_index, row.description].filter(Boolean).join(" · "),
})));
const emit = defineEmits(["stage"]);
</script>

<template>
  <fieldset class="choice-group">
    <legend class="visually-hidden">技能槽</legend>
    <div class="character-fields skill-fields">
      <div v-for="number in 4" :key="number">
        {{ number === 1 ? "常时技能" : "觉醒技能 " + (number - 1) }}
        <ResourcePicker kind="skill" :label="number === 1 ? '常时技能' : '觉醒技能 ' + (number - 1)"
          :choices="options" :value="form['skill_' + number]"
          @choose="form['skill_' + number] = $event; emit('stage')" />
      </div>
    </div>
  </fieldset>
</template>
