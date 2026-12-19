<script setup>
import { libraries } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import PreviewImage from "../characters/PreviewImage.vue";
import { api as characterApi } from "../characters/api.js";
import { computed, inject, reactive, watch } from "vue";

const props = defineProps({rules: Array, effect: {type: Object, required: true}, disabled: Boolean});
const emit = defineEmits(["saved"]);
const admin = inject("admin");
const form = reactive({});
const rule = computed(() => props.rules?.[Number(form.em_geo) - 1]);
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
    <legend>{{ effect.kind === 'special' ? '必杀' : '技能' }}效果</legend>
    <div v-if="effect.kind === 'special' && rule" class="d-flex align-items-center gap-3 mb-3">
      <PreviewImage :src="`${characterApi.specialTypes}/${Number(form.em_geo) - 1}/icon?attribute=0`" alt="必杀类型图标" />
      <pre class="mb-0 text-primary" aria-label="消除图形">{{ rule.shape?.join('\n').replaceAll('#', '■').replaceAll('.', '□') }}</pre>
      <div><strong>{{ rule.name }}</strong> · 基础倍率 ×{{ rule.rate }}
        <p class="form-hint">图标以炎属性为例，实际颜色由武将决定。</p>
      </div>
    </div>
    <p class="form-hint">修改会影响使用此记录的武将。字段用途随类型变化，部分参数尚未验证。</p>
    <div class="effect-fields">
      <label v-for="(_, key) in effect.values" :key="key">
        {{ labels[key] || key }} <small class="text-secondary">{{ key }}</small>
        <input v-model="form[key]" inputmode="decimal" maxlength="64" required :disabled="disabled" @input="stage">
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
