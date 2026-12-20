<script setup>
import { libraries } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import ResourceCard from "../shared/ResourceCard.vue";
import { computed, inject, reactive, watch } from "vue";

const props = defineProps({rules: Array, types: Array, effect: {type: Object, required: true}, disabled: Boolean});
const emit = defineEmits(["saved"]);
const admin = inject("admin");
const form = reactive({});
const rule = computed(() => props.rules?.[Number(form.em_geo) - 1]);
// Indexed by PuzzleSkillType, not by the one-based wire value.
const hint = computed(() => ({
  0: "五色分别填写攻击增量。0.15 表示提高 15%，无加成为 0。",
  1: "按敌方颜色填写减伤比例。0.15 表示减伤 15%，无减伤为 0。",
  3: "五色分别填写补珠增量。客户端按增量 × 1000 和叠加系数增加权重，未作用颜色填 0。",
  4: "主将攻击填增量。提高 15% 填 0.15。",
  5: "主将防御填减伤比例。减伤 15% 填 0.15。",
  6: "助战攻击填增量。提高 15% 填 0.15。",
  14: "五色分别填写保留比例。0.85 表示按叠加系数削减 15% 权重，未作用颜色填 1。",
  30: "五色分别填写生命倍率。1.15 表示提高 15%，未作用颜色填 1。",
})[Number(form.em_cnattypeid) - 1]);
const labels = {
  em_geo: "必杀类型", em_spattribute: "属性参数", em_spaticonid: "图标编号", em_spateffectid: "特效编号",
  em_cnattypeid: "技能类型", em_cnat_red: "炎", em_cnat_blue: "氷", em_cnat_green: "嵐",
  em_cnat_yellow: "聖", em_cnat_purple: "魔", em_cnat_pink: "回复块",
  em_cnat_leaderat: "主将攻击", em_cnat_friendat: "助战攻击", em_cnat_leaderdf: "主将防御",
  em_cnat_dropdaruma: "达摩掉落", em_cnat_dropitem: "道具掉落", em_cnat_dropbox: "宝箱掉落",
  em_cnat_countup: "计数参数", em_cnat_bossget: "首领获取", em_cnat_ci: "整数参数", em_cnat_cf: "倍率参数",
};
const effectChoices = computed(() => [
  {value: "0", name: "未启用"},
  ...(String(form.em_cnattypeid) === "10000" ? [{value: "10000", name: "未配置（10000）"}] : []),
  ...(props.types || []).map(type => ({...type, value: String(type.id + 1)})),
]);
let base, revision;
watch(() => props.effect, effect => {
  for (const key of Object.keys(form)) delete form[key];
  Object.assign(form, effect.values);
  base = {...effect.values};
  revision = effect.revision;
}, {immediate: true});

function stage() {
  const {id, kind} = props.effect;
  admin.queue.stage(`skill-effect:${kind}:${id}`, base, {...form}, revision, async (previous, next, expected) => {
    const changes = Object.fromEntries(Object.entries(next).filter(([key, value]) => value !== previous[key]));
    return admin.post(libraries[kind].effect, {
      id, kind, changes, expected: typeof expected === "string" ? expected : expected.revision,
    });
  }, (saved, result) => {
    for (const key of Object.keys(saved))
      if (form[key] === saved[key]) form[key] = result.values[key];
    base = result.values;
    revision = result.revision;
    emit("saved", props.effect, result);
    return result.values;
  });
}
</script>

<template>
  <fieldset class="choice-group" :disabled="disabled">
    <legend>{{ effect.kind === 'special' ? '必杀效果' : '本级技能参数' }}</legend>
    <p class="form-hint">修改会影响使用此记录的武将。</p>
    <p v-if="hint" class="alert alert-info py-2">{{ hint }}</p>
    <div class="effect-fields">
      <div v-for="(_, key) in effect.values" :key="key">
        {{ labels[key] || key }} <small class="text-secondary">{{ key }}</small>
        <ResourcePicker v-if="key === 'em_cnattypeid'" kind="effect" label="技能效果" :value="form[key]"
          :choices="effectChoices" :disabled="disabled" @choose="form[key] = $event; stage()" />
        <input v-else :aria-label="labels[key] || key" v-model="form[key]" inputmode="decimal" maxlength="64" required :disabled="disabled" @input="stage">
      </div>
    </div>
  </fieldset>
  <fieldset v-if="effect.kind === 'special'" class="choice-group">
  <ResourcePicker kind="special" :disabled="disabled"
    @choose="form.em_geo = $event; stage()">
    <div v-if="rule" class="special-preview d-flex align-items-center gap-2 mb-2">
      <ResourceCard kind="special" :entry="{id: Number(form.em_geo) - 1, icon: Number(form.em_geo) - 1,
        name: rule.name, detail: '基础倍率 ×' + rule.rate}" />
    </div>
  </ResourcePicker>
  </fieldset>
</template>

<style scoped>
.effect-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); gap: .25rem 1rem; }
.effect-fields > div > input { width: 100%; }
.effect-fields > div { font-size: .9rem; margin: .2rem 0; }
.special-preview img { object-fit: contain; width: 3rem; height: 3rem; }
</style>
