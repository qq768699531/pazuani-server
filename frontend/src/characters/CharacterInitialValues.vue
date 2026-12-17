<script setup>
import { api } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import { inject, reactive, watch } from "vue";

const props = defineProps({id: {type: Number, required: true}, values: {type: Object, required: true},
  revision: {type: String, required: true}, awakeModelId: {type: Number, required: true}});
const emit = defineEmits(["saved"]);
const admin = inject("admin");
const form = reactive({});
const fields = [["model_id", "模型 ID"], ["hp_up", "初始觉醒生命加成"],
  ["atk_up", "初始觉醒攻击加成"], ["rec_up", "初始觉醒回复加成"],
  ["lv", "初始觉醒等级"], ["cost", "觉醒费用系数"]];
let base, revision;
watch(() => [props.id, props.values, props.revision], () => {
  Object.assign(form, props.values);
  base = {...props.values};
  revision = props.revision;
}, {immediate: true});

function stage() {
  const id = props.id;
  admin.queue.stage(`character-initial:${id}`, base, {...form}, revision, async (previous, next, expected) => {
    const changes = Object.fromEntries(Object.entries(next).filter(([key, value]) => value !== previous[key]));
    return admin.post(api.characterInitialValues, {
      id, changes, expected: typeof expected === "string" ? expected : expected.revision,
    });
  }, (saved, result) => {
    for (const key of Object.keys(saved))
      if (form[key] === saved[key]) form[key] = result.values[key];
    base = result.values;
    revision = result.revision;
    emit("saved", result);
    return result.values;
  });
}
</script>

<template>
  <fieldset class="choice-group">
    <legend>模型与觉醒初始值</legend>
    <p class="form-hint">觉醒初始值只影响之后授予的实例，不修改已持有角色；费用和成长使用当前服务器规则，并非原版规则。</p>
    <p class="form-hint">模型仅可换成已有武将使用的非零 ID；存在玩家数据或抽卡历史、或剧情依赖原模型时拒绝变更。
      已配置模型不保证素材可用，预览将明确显示缺失原因。</p>
    <div class="row g-3">
      <label v-for="[key, label] in fields" :key="key" class="col-12 col-sm-6 col-xl-4">{{ label }}
        <input v-model="form[key]" class="form-control" inputmode="numeric" maxlength="10" required @input="stage">
      </label>
    </div>
    <ResourcePicker :key="id" kind="model" @choose="form.model_id = $event; stage()" />
    <p class="form-hint mb-0">初始觉醒等级须符合当前规则；满级标志随等级自动设置。觉醒模型 {{ awakeModelId }} 暂不可编辑。</p>
  </fieldset>
</template>
