<script setup>
import { computed } from "vue";

const props = defineProps({ row: { type: Object, required: true }, model: Number, name: String });
const selectedName = computed(() => props.row.nameOptions?.includes(props.name) ? props.name : props.row.name);
const source = page => "https://puzani.wiki.fc2.com/wiki/" + encodeURIComponent(page);
const association = { pair: "普通与闪光版配对推定", panel: "图鉴与立绘或海报交叉核对", series: "依同组进化和立绘推定" };
const kind = { card: "详情卡", list: "汇总表", rating: "评价页" };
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
      <strong>FC2 Wiki · {{ row.superseded ? "原表旧号" : "No." + row.number }} {{ selectedName }}</strong>
      <span class="text-body-secondary">{{ row.attribute }}{{ row.stars ? " " + row.stars + " 星" : "" }}
        <span v-if="row.starsInferred">（星级推定）</span>
        <template v-if="row.cost"> · Cost {{ row.cost }}</template>
        <template v-if="row.maxLevel"> · 最高 Lv{{ row.maxLevel }}</template>
      </span>
    </div>
    <div v-if="row.wikiNumber" class="text-warning-emphasis">
      FC2 原记 No.{{ row.wikiNumber }}，{{ row.superseded ? "与游戏截图冲突，仅按立绘保留资料，编号待核。" : "编号以游戏截图为准。" }}
    </div>
    <div v-if="row.nameOptions">
      候选名称 · {{ row.nameOptions.join(" / ") }}
      <span class="text-body-secondary">（可在基础信息中改名）</span>
    </div>
    <div v-if="row.alias">其他表记 · {{ row.alias }}</div>
    <div v-if="row.ambiguous" class="text-warning-emphasis">同号异名或版本冲突，仅供核对。</div>
    <div v-else-if="row.model" class="text-body-secondary">
      模型 {{ row.model }} · {{ association[row.basis] ?? "图鉴头像比对" }}<span v-if="['series', 'pair'].includes(row.basis)">（测试兼容）</span>
      <span v-if="row.pairedModel && row.retained"> · 配对模型 {{ row.pairedModel }} · 主体保留 {{ (row.retained * 100).toFixed(3) }}%</span>
      <span v-if="model != null && row.model !== model" class="text-warning-emphasis"> · 当前模型不同</span>
    </div>
    <div v-else class="text-body-secondary">按图鉴编号写入，模型待核。</div>
    <div v-if="row.modelNote" class="text-body-secondary">{{ row.modelNote }}</div>
    <div v-if="name && selectedName && name !== selectedName" class="text-warning-emphasis">资料名称与当前武将不同，请核对形态。</div>
    <div v-if="row.hp || row.attack || row.recovery">初始 HP {{ row.hp ?? "—" }} · 攻击 {{ row.attack ?? "—" }} · 回复 {{ row.recovery ?? "—" }}</div>
    <div v-if="row.maxHp || row.maxAttack || row.maxRecovery">满级 HP {{ row.maxHp ?? "—" }} · 攻击 {{ row.maxAttack ?? "—" }} · 回复 {{ row.maxRecovery ?? "—" }}</div>
    <div v-if="row.special">必杀 · {{ row.special }}</div>
    <div v-if="row.skillEffect">常时效果 · {{ row.skillEffect }}</div>
    <div v-if="row.skills?.[0]">常时 · {{ row.skills[0] }}</div>
    <template v-for="(skill, i) in row.skills?.slice(1)" :key="i">
      <div v-if="skill">觉醒 {{ i + 1 }} · {{ skill }}</div>
    </template>
    <div v-if="row.previous">进化前 · {{ row.previous }}</div>
    <div v-if="row.next">进化后 · {{ row.next }}</div>
    <div v-if="materials">进化素材 · {{ materials }}</div>
    <div v-if="row.awakeningLimit">觉醒素材 · 适用于 {{ row.awakeningLimit }} 星及以下的武将</div>
    <div v-if="row.partial" class="text-warning-emphasis">详情卡标题与内页编号不同，数值采用汇总表。</div>
    <div v-if="row.skillNote" class="text-body-secondary">{{ row.skillNote }}</div>
    <details v-if="row.skillReports?.length">
      <summary>查看技能原文</summary>
      <div v-for="(item, i) in row.skillReports" :key="i">
        {{ item.page }} · {{ item.skills.map(label => label || "—").join(" / ") }}
        <span v-if="item.effect"> · {{ item.effect }}</span>
      </div>
    </details>
    <div v-if="row.reviewNote" class="text-body-secondary">{{ row.reviewNote }}
      <span v-if="row.screenNo">截图 No.{{ row.screenNo }}</span>
    </div>
    <div v-if="row.growthNote">{{ row.growthNote }}
      <a v-if="row.growthSource" :href="row.growthSource" target="_blank" rel="noopener noreferrer">数值出处 ↗</a>
    </div>
    <div v-if="row.disputed" class="text-warning-emphasis">
      待核对 · {{ row.disputed.map(key => fields[key]).join("、") }}
      <div v-for="(report, i) in row.reports" :key="i">
        {{ report.page }} {{ kind[report.kind] }} ·
        {{ Object.entries(report.values).map(([k, v]) => fields[k] + " " + v).join(" / ") }}
      </div>
    </div>
    <div class="d-flex flex-wrap gap-2">
      <a v-for="page in row.pages" :key="page" :href="source(page)" target="_blank" rel="noopener noreferrer">{{ page }} ↗</a>
    </div>
  </article>
</template>
