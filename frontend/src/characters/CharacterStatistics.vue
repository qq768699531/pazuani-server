<script setup>
import { api } from "./api.js";
import { inject, reactive, watch } from "vue";

const props = defineProps({id: {type: Number, required: true}, values: {type: Object, required: true},
  revision: {type: String, required: true}});
const admin = inject("admin");
const fields = [
  ["em_hpmini", "初始生命"], ["em_hpmax", "最大生命"],
  ["em_atmini", "初始攻击"], ["em_atmax", "最大攻击"],
  ["em_remini", "初始回复"], ["em_remax", "最大回复"],
  ["em_hprate", "生命成长率（em_hprate）"], ["em_atrate", "攻击成长率（em_atrate）"],
  ["em_rerate", "回复成长率（em_rerate）"], ["em_defrate", "防御率（em_defrate）"],
  ["em_maxlv", "等级上限"],
  ["awake_skill_1", "技能 2 觉醒等级"], ["awake_skill_2", "技能 3 觉醒等级"],
  ["awake_skill_3", "技能 4 觉醒等级"],
];
const form = reactive({});
let base, revision;
watch(() => [props.id, props.values, props.revision], () => {
  Object.assign(form, props.values);
  base = {...props.values};
  revision = props.revision;
}, {immediate: true});

function stage() {
  const id = props.id;
  admin.queue.stage(`character-statistics:${id}`, base, {...form}, revision, async (previous, next, expected) => {
    const changes = Object.fromEntries(Object.entries(next).filter(([key, value]) => value !== previous[key]));
    return admin.post(api.characterStatistics, {
      id, changes, expected: typeof expected === "string" ? expected : expected.revision,
    });
  }, (saved, result) => {
    for (const key of Object.keys(saved))
      if (form[key] === saved[key]) form[key] = result.values[key];
    base = result.values;
    revision = result.revision;
    return result.values;
  });
}
</script>

<template>
  <fieldset class="choice-group">
    <legend>成长数值</legend>
    <p class="form-hint">这些数值影响使用该定义的角色；保存时校验协议整数范围。</p>
    <p class="form-hint">有玩家持有该武将时不能修改等级上限。</p>
    <p class="form-hint">成长率按原始协议值保存，游戏内效果及计算规则尚未验证。</p>
    <p class="form-hint">测试兼容规则保留技能 1，另启用达到门槛的最高一槽。三个等级按升序填写，未用的后续槽填 1000，全部填 0 关闭觉醒技能。</p>
    <div class="row g-3">
      <label v-for="[key, label] in fields" :key="key" class="col-12 col-sm-6 col-xl-4">{{ label }}
        <input v-model="form[key]" class="form-control" :inputmode="key.endsWith('rate') ? 'decimal' : 'numeric'" maxlength="64" required @input="stage">
      </label>
    </div>
  </fieldset>
</template>
