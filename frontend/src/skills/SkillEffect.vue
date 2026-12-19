<script setup>
import { libraries } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import PreviewImage from "../characters/PreviewImage.vue";
import { api as characterApi } from "../characters/api.js";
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
    <div v-if="effect.kind === 'special' && rule" class="special-preview d-flex align-items-center gap-3 mb-3">
      <PreviewImage :src="`${characterApi.specialTypes}/${Number(form.em_geo) - 1}/icon?attribute=0`" alt="必杀类型图标" />
      <div><strong>{{ rule.name }}</strong> · 基础倍率 ×{{ rule.rate }}
        <p class="form-hint">炎属性预览</p>
      </div>
    </div>
    <p class="form-hint">修改会影响使用此记录的武将。字段用途随类型变化，部分参数尚未验证。</p>
    <p v-if="hint" class="alert alert-info py-2">{{ hint }}</p>
    <div class="effect-fields">
      <label v-for="(_, key) in effect.values" :key="key">
        {{ labels[key] || key }} <small class="text-secondary">{{ key }}</small>
        <select v-if="key === 'em_cnattypeid'" v-model="form[key]" class="form-select" @change="stage">
          <option value="0">未启用</option>
          <option v-if="form[key] === '10000'" value="10000">未配置（10000）</option>
          <option v-for="type in types" :key="type.id" :value="String(type.id + 1)">
            #{{ type.id }} · {{ type.name }}
          </option>
        </select>
        <input v-else v-model="form[key]" inputmode="decimal" maxlength="64" required :disabled="disabled" @input="stage">
      </label>
    </div>
    <ResourcePicker v-if="effect.kind === 'special'" kind="special" :disabled="disabled"
      @choose="form.em_geo = $event; stage()" />
  </fieldset>
</template>

<style scoped>
.effect-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); gap: .25rem 1rem; }
.effect-fields label > input { width: 100%; }
.effect-fields label { font-size: .9rem; }
pre { font-size: 1.25rem; line-height: 1.05; letter-spacing: .1em; }
:deep(.preview-image) { max-height: 5rem; max-width: 5rem; }
</style>
