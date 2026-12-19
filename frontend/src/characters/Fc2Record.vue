<script setup>
import { computed } from "vue";

const props = defineProps({ row: { type: Object, required: true }, model: Number, name: String });
const source = page => "https://puzani.wiki.fc2.com/wiki/" + encodeURIComponent(page);
const fields = {
  attribute: "属性", stars: "星级", cost: "Cost", maxLevel: "等级上限",
  hp: "初始 HP", attack: "初始攻击", recovery: "初始回复",
  maxHp: "满级 HP", maxAttack: "满级攻击", maxRecovery: "满级回复",
  special: "必杀", previous: "进化前", next: "进化后",
  skill_1: "常时能力", skill_2: "觉醒 1", skill_3: "觉醒 2", skill_4: "觉醒 3",
};
const materials = computed(() => {
  const counts = new Map();
  for (const item of props.row.materials ?? []) counts.set(item, (counts.get(item) ?? 0) + 1);
  return Array.from(counts, ([item, count]) => count > 1 ? item + " ×" + count : item).join("、");
});
</script>

<template>
  <article class="border-top py-2">
    <div class="d-flex flex-wrap justify-content-between gap-1">
      <strong>FC2 Wiki · No.{{ row.number }} {{ row.name }}</strong>
      <span class="text-body-secondary">{{ row.attribute }}{{ row.stars ? " " + row.stars + " 星" : "" }}
        <span v-if="row.starsInferred">（星级推定）</span>
        <template v-if="row.cost"> · Cost {{ row.cost }}</template>
        <template v-if="row.maxLevel"> · 最高 Lv{{ row.maxLevel }}</template>
      </span>
    </div>
    <div v-if="row.alias">Wiki 表记 · {{ row.alias }}</div>
    <div v-if="row.ambiguous" class="text-warning-emphasis">同号异名或版本冲突，仅供核对。</div>
    <div v-else-if="row.model" class="text-body-secondary">
      模型 {{ row.model }} · {{ row.basis === "pair" ? "普通与闪光版配对推定" : row.basis === "name" ? "依已有同名形态推定" : "图鉴头像比对" }}
      <span v-if="model != null && row.model !== model" class="text-warning-emphasis"> · 当前模型不同</span>
    </div>
    <div v-else class="text-body-secondary">仅有编号资料，未绑定模型。</div>
    <div v-if="name && name !== row.name" class="text-warning-emphasis">资料名称与当前武将不同，请核对形态。</div>
    <div v-if="row.hp || row.attack || row.recovery">初始 HP {{ row.hp ?? "—" }} · 攻击 {{ row.attack ?? "—" }} · 回复 {{ row.recovery ?? "—" }}</div>
    <div v-if="row.maxHp || row.maxAttack || row.maxRecovery">满级 HP {{ row.maxHp ?? "—" }} · 攻击 {{ row.maxAttack ?? "—" }} · 回复 {{ row.maxRecovery ?? "—" }}</div>
    <div v-if="row.special">必杀 · {{ row.special }}</div>
    <div v-if="row.skills?.[0]">常时 · {{ row.skills[0] }}</div>
    <template v-for="(skill, i) in row.skills?.slice(1)" :key="i">
      <div v-if="skill">觉醒 {{ i + 1 }} · {{ skill }}{{ skill.includes('[+') ? '' : '（门槛待核）' }}</div>
    </template>
    <div v-if="row.previous">进化前 · {{ row.previous }}</div>
    <div v-if="row.next">进化后 · {{ row.next }}</div>
    <div v-if="materials">进化素材 · {{ materials }}</div>
    <div v-if="row.awakeningLimit">觉醒素材 · 适用于 {{ row.awakeningLimit }} 星及以下的武将</div>
    <div v-if="row.partial" class="text-warning-emphasis">详情卡的两个编号不同，只取汇总表。</div>
    <div v-if="row.disputed" class="text-warning-emphasis">来源不一致，已略去{{ row.disputed.map(key => fields[key]).join("、") }}。</div>
    <div class="d-flex flex-wrap gap-2">
      <a v-for="page in row.pages" :key="page" :href="source(page)" target="_blank" rel="noopener noreferrer">{{ page }} ↗</a>
    </div>
  </article>
</template>
