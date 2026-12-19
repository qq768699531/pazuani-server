<script setup>
import { computed } from "vue";
import { citations, describe, forum } from "./research.js";
import portraits from "../../../docs/character_screen_matches.json";
import supplement from "../../../docs/character_supplement.json";
import matches from "../../../docs/character_post_matches.json";

const props = defineProps({ row: Object, name: String, model: Number });
const match = computed(() => props.row.source === "screen" && portraits[props.row.number]);
const skills = computed(() => props.row.skills ?? [props.row.skill, ...(props.row.awake ?? [])].map(describe));
</script>

<template>
  <article class="border-top py-2">
    <div class="d-flex flex-wrap align-items-center gap-2">
      <a v-for="[title, url] in citations(row)" :key="url" :href="url" target="_blank" rel="noopener noreferrer">{{ title }} ↗</a>
      <span v-if="row.number" class="text-body-secondary">{{ row.image ? "截图" : "图鉴号" }} No.{{ row.number }}</span>
      <span v-else class="text-body-secondary">{{ row.source === "notes" ? "同名笔记" : "武将截图" }} · 原文未编号，形态待核</span>
    </div>
    <strong>{{ row.name || row.reportedName || (row.nameFragment ? "名称片段 · " + row.nameFragment : "名称待核") }}
      <span v-if="row.stars"> · {{ row.stars }} 星</span>
      · {{ row.attribute || "属性待核" }}
      <span v-if="row.cost"> · Cost {{ row.cost }}</span>
      <span v-if="row.slots"> · 加护 {{ row.slots }} 孔</span>
    </strong>
    <div v-if="row.sourceNo" class="text-warning-emphasis">探索表原记 No.{{ row.sourceNo }}，经确认更正为 No.{{ row.number }}。</div>
    <div v-if="row.appearance">头像 · {{ row.appearance }}<span v-if="row.reportedName"> · 原帖名称 {{ row.reportedName }}</span></div>
    <div v-if="row.image">
      <span v-if="row.maxLevel">等级上限 {{ row.maxLevel }} · </span>
      <a :href="row.image" target="_blank" rel="noopener noreferrer">{{ row.appearance ? "图鉴截图" : "详情截图" }} ↗</a>
      <span v-if="row.awakening">（觉醒 +{{ row.awakening }}）</span>
      <a v-if="row.detailImage" :href="row.detailImage" target="_blank" rel="noopener noreferrer"> · 进化画面 ↗</a>
      <template v-if="row.maxImage">
        · <a :href="forum(row.maxPost)" target="_blank" rel="noopener noreferrer">满级出处 ↗</a>
        · <a :href="row.maxImage" target="_blank" rel="noopener noreferrer">满级截图 ↗</a>（觉醒 +{{ row.maxAwakening }}）
      </template>
      <template v-for="item in row.additional" :key="item.image">
        · <a :href="item.url" target="_blank" rel="noopener noreferrer">补图出处 ↗</a>
        · <a :href="item.image" target="_blank" rel="noopener noreferrer">{{ item.label }} ↗</a>
      </template>
    </div>
    <div v-if="row.hp">初始 HP {{ row.hp }} · 攻击 {{ row.attack }} · 回复 {{ row.recovery }}</div>
    <div v-if="row.maxHp">满级 HP {{ row.maxHp }} · 攻击 {{ row.maxAttack }} · 回复 {{ row.maxRecovery }}</div>
    <div v-if="row.observation">Lv{{ row.observation.level }} 画面 HP {{ row.observation.hp }} · 攻击 {{ row.observation.attack }} · 回复 {{ row.observation.recovery }}</div>
    <div v-if="row.special">必杀 · {{ row.special }}<span v-if="row.power"> · 威力 {{ row.power }}%</span></div>
    <template v-for="(skill, i) in skills" :key="i">
      <div v-if="skill">{{ i ? "觉醒 " + i : "常时" }} · {{ skill }}</div>
    </template>
    <div v-if="row.firstUnlock != null && !skills[1]?.includes('[+')">第一觉醒门槛 +{{ row.firstUnlock }}</div>
    <div v-if="row.awakeNote">{{ row.awakeNote }}</div>
    <div v-if="row.detail">{{ row.detail }}</div>
    <div v-if="row.attribute" class="text-body-secondary">属性按{{ row.image ? "头像或立绘外框" : "表格底色" }}推定。</div>
    <div v-if="match || row.model">比对模型 {{ match?.model || row.model }}
      <span v-if="match?.basis || row.basis"> · {{ match?.basis || row.basis }}</span>
      <span v-if="row.correlation"> · 头像相关系数 {{ row.correlation }}</span>
    </div>
    <div v-if="row.source === 'quest' && model && supplement.quests[row.number] === model && !matches[row.number]" class="text-warning-emphasis">立绘按同组角色和进化形态推定。</div>
    <div v-if="row.conflict || (name && row.name && name !== row.name)" class="text-warning-emphasis">同编号资料与当前名称或其他记录有出入，待核。</div>
  </article>
</template>
