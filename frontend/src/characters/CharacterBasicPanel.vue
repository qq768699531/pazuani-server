<script setup>
import { computed } from "vue";
import references from "./famitsu.json";
import AttributeIcon from "./AttributeIcon.vue";

const props = defineProps({
  creating: Boolean,
  form: { type: Object, required: true },
  data: { type: Object, required: true },
  attributes: { type: Array, required: true },
});
const emit = defineEmits(["stage"]);
// 报道配图 No_ 与模型资源同名，库内图鉴号可能是连续序号。
const reference = computed(() => references[props.data.model_id]);
</script>

<template>
  <div class="row g-3">
    <label class="col-12 col-md-6">图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <label v-if="creating" class="col-12 col-md-6">模型 ID
      <input v-model="form.model_id" class="form-control" type="number" min="1" max="2147483647" required>
    </label>
    <label class="col-12 col-md-6">名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <label class="col-12 col-md-6">星级
      <select v-model="form.star_id" class="form-select" @change="emit('stage')">
        <option v-for="star in data.stars" :key="star.star_id" :value="star.star_id">{{ star.star_level }}星</option>
      </select>
    </label>
  </div>

  <fieldset class="choice-group">
    <legend>属性</legend>
    <div class="d-flex flex-wrap align-items-center gap-2">
      <label v-for="(name, index) in attributes" :key="index" class="choice attribute-choice" :title="name">
        <input v-model="form.attribute" type="radio" name="attribute" :value="index" :aria-label="name" @change="emit('stage')">
        <AttributeIcon :attribute="index" :label="name" />
      </label>
    </div>
  </fieldset>

  <aside v-if="reference" class="small rounded bg-body-tertiary p-3" aria-label="报道参考">
    <a :href="`https://app.famitsu.com/${reference.source}/`" target="_blank" rel="noopener noreferrer">ファミ通App · {{ reference.source.slice(0, 8) }}</a>
    <a v-if="reference.artSource" :href="`https://app.famitsu.com/${reference.artSource}/`" target="_blank" rel="noopener noreferrer"> · 配图</a>
    <strong class="d-block my-1">模型 {{ data.model_id }} {{ reference.name }}</strong>
    {{ reference.attribute }}{{ reference.inferred ? "（按配色推定）" : "" }} · {{ reference.stars ? reference.stars + "星" : "星级未知" }} · Cost {{ reference.cost }} · 等级上限 {{ reference.maxLevel }}
    <div>初始 HP {{ reference.hp }} · 攻击 {{ reference.attack }} · 回复 {{ reference.recovery }}</div>
    <div v-if="reference.maxHp">满级 HP {{ reference.maxHp }} · 攻击 {{ reference.maxAttack }} · 回复 {{ reference.maxRecovery }}</div>
    <div>常时 · {{ reference.skill.name }}{{ reference.skill.level ? "LV" + reference.skill.level : "" }} · {{ reference.skill.description }}
      <span v-if="reference.skill.grade">（{{ reference.skill.grade }}）</span></div>
    <div>必杀 · {{ reference.special }}（em_geo {{ reference.geo }}）{{ reference.specialText }}</div>
    <div v-if="reference.power">报道威力 {{ reference.power }}% · 上方倍率按客户端图形计算</div>
    <div v-if="!reference.maxHp" class="text-warning-emphasis">满级参数未知，库中原值可能低于初始值。</div>
    <div>觉醒技能与加护孔数待核实</div>
  </aside>
</template>
