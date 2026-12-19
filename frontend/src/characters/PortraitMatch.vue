<script setup>
import { computed } from "vue";
import fc2 from "../../../backend/account/fc2.json";
import panels from "../../../docs/character_panels.json";
import posterUrls from "../../../docs/character_poster_urls.json";
import famitsu from "./famitsu.json";
import { modelImage } from "../shared/resources.js";

const props = defineProps({match: {type: Object, required: true}, name: String});
const wiki = computed(() => props.match.source && fc2.find(row =>
  row.model === props.match.source && !row.ambiguous));
const poster = computed(() => panels[props.match.source]);
const report = computed(() => {
  const row = famitsu[props.match.source];
  return row?.name === props.match.name ? row : null;
});
const reference = computed(() => wiki.value ?? poster.value ?? report.value);
const basis = computed(() => {
  if (props.match.mirrored != null) return props.match.mirrored ? "镜像立绘" : "同立绘";
  return props.match.source ? "同组形态" : "立绘";
});
</script>

<template>
  <article class="border-top py-2" aria-label="立绘比对">
    <strong>{{ basis }}推定 · {{ match.name }}{{ match.provisional ? "（描述暂名）" : "" }}</strong>
    <span v-if="match.attribute"> · 推定属性 {{ match.attribute }}</span>
    <div class="text-warning-emphasis">仅用于测试兼容。图鉴号须另据原始资料核对。</div>
    <div v-if="name && name !== match.name" class="text-warning-emphasis">当前名称与立绘推定名称不同。</div>
    <div v-if="match.note">{{ match.note }}</div>
    <a v-if="match.url" :href="match.url" target="_blank" rel="noopener noreferrer">来源网页 ↗</a>
    <template v-if="match.source">
      <div class="mt-1">
        <a :href="modelImage(match.source)" target="_blank" rel="noopener noreferrer">参照模型 {{ match.source }} ↗</a>
        <span v-if="reference"> · {{ reference.name }}</span>
      </div>
      <div class="d-flex flex-wrap gap-2">
        <a v-for="page in wiki?.pages" :key="page"
          :href="'https://puzani.wiki.fc2.com/wiki/' + encodeURIComponent(page)"
          target="_blank" rel="noopener noreferrer">FC2 Wiki · {{ page }} ↗</a>
        <a v-if="poster" :href="posterUrls[poster.poster]" target="_blank" rel="noopener noreferrer">活动海报 ↗</a>
        <a v-if="report" :href="`https://app.famitsu.com/${report.source}/`" target="_blank" rel="noopener noreferrer">ファミ通App ↗</a>
      </div>
      <div v-if="match.mirrored == null" class="text-body-secondary">仅参照同组形态，不沿用其图鉴号和参数。</div>
      <details v-else-if="reference">
        <summary>查看参照形态的资料（图鉴号独立）</summary>
        <div v-if="reference.number">参照形态 No.{{ reference.number }}</div>
        <div>
          <span v-if="reference.attribute">{{ reference.attribute }} </span>
          <span v-if="reference.stars">{{ reference.stars }} 星 </span>
          <span v-else-if="poster?.stars">{{ poster.stars }} 星（海报） </span>
          <span v-if="reference.cost != null">Cost {{ reference.cost }} </span>
          <span v-if="reference.maxLevel">最高 Lv{{ reference.maxLevel }}</span>
        </div>
        <div v-if="reference.hp || reference.attack || reference.recovery">
          初始 HP {{ reference.hp ?? "—" }} · 攻击 {{ reference.attack ?? "—" }} · 回复 {{ reference.recovery ?? "—" }}
        </div>
        <div v-if="reference.maxHp || reference.maxAttack || reference.maxRecovery">
          满级 HP {{ reference.maxHp ?? "—" }} · 攻击 {{ reference.maxAttack ?? "—" }} · 回复 {{ reference.maxRecovery ?? "—" }}
        </div>
        <div v-if="reference.special">必杀 · {{ reference.special }}</div>
        <div v-if="reference.skill">常时 · {{ reference.skill.name }}</div>
        <template v-for="(skill, index) in reference.skills" :key="index">
          <div v-if="skill">{{ index ? "觉醒 " + index : "常时" }} · {{ skill }}</div>
        </template>
        <div v-if="reference.skillNote" class="text-body-secondary">{{ reference.skillNote }}</div>
      </details>
    </template>
  </article>
</template>
