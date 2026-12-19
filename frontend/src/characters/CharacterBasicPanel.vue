<script setup>
import { computed } from "vue";
import quest from "./quest.json";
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

  <aside v-if="!creating && quest[data.collection_no]" class="small rounded bg-body-tertiary p-3">
    <strong>图鉴号 No.{{ data.collection_no }} · {{ quest[data.collection_no].name }}</strong>
    <div>探索表记录 {{ quest[data.collection_no].stars }} 星，按底色推定{{ quest[data.collection_no].attribute }}属性。现有模型 {{ data.model_id }} 的立绘待核。</div>
    <div>技能页可核对原表的常时技能与觉醒门槛。必杀及成长数值沿用测试兼容配置。</div>
  </aside>
  <aside v-if="reference" class="small rounded bg-body-tertiary p-3" aria-label="报道参考">
    <a :href="`https://app.famitsu.com/${reference.source}/`" target="_blank" rel="noopener noreferrer">ファミ通App · {{ reference.source.slice(0, 8) }}</a>
    <a v-if="reference.artSource" :href="`https://app.famitsu.com/${reference.artSource}/`" target="_blank" rel="noopener noreferrer"> · 配图</a>
    <strong class="d-block my-1">模型 {{ data.model_id }} {{ reference.name }}</strong>
    <div v-if="reference.number">旧图鉴 No.{{ reference.number }}</div>
    <div v-if="reference.compat" class="text-warning-emphasis">测试兼容命名，按五色立绘与攻略通称推定。技能中的「～」表示目标属性未确认。</div>
    {{ reference.attribute }}{{ reference.inferred ? "（按配色推定）" : "" }} · {{ reference.stars ? reference.stars + "星" : "星级未知" }}
    <span v-if="reference.cost != null"> · Cost {{ reference.cost }} · 等级上限 {{ reference.maxLevel }}</span>
    <div v-if="reference.hp != null">初始 HP {{ reference.hp }} · 攻击 {{ reference.attack }} · 回复 {{ reference.recovery }}</div>
    <div v-if="reference.maxHp">满级 HP {{ reference.maxHp }} · 攻击 {{ reference.maxAttack }} · 回复 {{ reference.maxRecovery }}</div>
    <div v-if="reference.skill">常时 · {{ reference.skill.name }}{{ reference.skill.level ? "LV" + reference.skill.level : "" }} · {{ reference.skill.description }}
      <span v-if="reference.skill.turns">延迟 {{ reference.skill.turns }} 回合</span>
      <span v-if="reference.skill.grade">（{{ reference.skill.grade }}）</span></div>
    <div v-if="reference.special">必杀 · {{ reference.special }}（em_geo {{ reference.geo }}）{{ reference.specialText }}</div>
    <div v-if="reference.power">报道威力 {{ reference.power }}% · 上方倍率按客户端图形计算</div>
    <div v-if="reference.hp == null" class="text-warning-emphasis">缺少成长数值、必杀或其他字段时，保留测试兼容配置。</div>
    <div v-else-if="!reference.maxHp" class="text-warning-emphasis">满级参数未知，库中原值可能低于初始值。</div>
    <div>觉醒技能与加护孔数待核实</div>
  </aside>
</template>
