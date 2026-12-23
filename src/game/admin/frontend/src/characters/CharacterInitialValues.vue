<script setup>
import { api } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import { useCharacterValues } from "./useCharacterValues.js";

const props = defineProps({id: {type: Number, required: true}, values: Object, revision: String,
  awakeModelId: Number, activeTab: {type: String, default: "model"}});
const emit = defineEmits(["saved"]);
const {form, stage} = useCharacterValues(props, "character-initial", api.characterInitialValues,
  result => emit("saved", result));
const fields = [["hp_up", "生命加成"], ["atk_up", "攻击加成"], ["rec_up", "回复加成"],
  ["lv", "初始觉醒等级"], ["cost", "觉醒费用系数"]];
</script>

<template>
  <div v-show="activeTab === 'model'" id="detail-panel-model" class="tab-pane"
    :class="{active: activeTab === 'model'}" role="tabpanel" aria-labelledby="detail-tab-model">
    <div class="model-editor">
      <slot />
      <div v-if="values">
        <label>模型 ID
          <input v-model="form.model_id" class="form-control" inputmode="numeric" maxlength="10" required @input="stage">
        </label>
        <p class="form-hint">觉醒模型 #{{ awakeModelId }}（只读）</p>
        <p class="form-hint">仅可换用已有武将的非零模型。存在玩家数据、抽卡历史或剧情依赖时无法更换。</p>
        <ResourcePicker kind="model" @choose="form.model_id = $event; stage()" />
      </div>
      <p v-else class="text-body-secondary">暂无模型配置。</p>
    </div>
  </div>
  <div v-show="activeTab === 'awakening'" id="detail-panel-awakening" class="tab-pane"
    :class="{active: activeTab === 'awakening'}" role="tabpanel" aria-labelledby="detail-tab-awakening">
    <template v-if="values">
      <div class="character-fields">
        <label v-for="[key, label] in fields" :key="key">{{ label }}
          <input v-model="form[key]" class="form-control" inputmode="numeric" maxlength="10" required @input="stage">
        </label>
      </div>
      <p class="form-hint">觉醒初始值仅影响之后发放的武将。</p>
    </template>
    <p v-else class="text-body-secondary">暂无觉醒初始值。</p>
  </div>
</template>
