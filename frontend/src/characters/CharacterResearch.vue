<script setup>
import { computed, ref, watch } from "vue";
import Fc2Record from "./Fc2Record.vue";
import fc2 from "../../../backend/account/fc2.json";
import quest from "./quest.json";
import notes from "./notes.json";

const props = defineProps({ collectionNo: [Number, String] });
const expanded = ref(false);
const query = ref("");
// The shortcut follows the current character. A typed search stays independent.
const search = computed({
  get: () => query.value ?? (props.collectionNo == null ? "" : `No.${props.collectionNo}`),
  set: value => { query.value = value; },
});
const sources = {
  quest: "https://forum.gamer.com.tw/C.php?bsn=23829&snA=221",
  notes: "https://note.com/4ramak1/n/nafc99a29647f#5a240a29-5c62-4465-a35f-9655828a14d9",
};
const entries = [
  ...Object.entries(quest).map(([number, row]) => ({ ...row, number, source: "quest" })),
  ...notes.map(row => ({ source: "notes", ...row })),
  ...fc2.map(row => ({ ...row, source: "fc2" })),
];
const normalize = text => text.normalize("NFKC").toLowerCase().replace(/\s/g, "");
const term = computed(() => normalize(search.value));
const results = computed(() => {
  if (!term.value) return entries;
  if (/^no[.]\d+$/.test(term.value)) return entries.filter(row => Number(row.number) === Number(term.value.slice(3)));
  return entries.filter(row => normalize([
    row.number, row.name, row.attribute, row.stars + "星", describe(row.skill),
    ...(row.awake ?? []).map(describe), row.detail, row.alias, row.special, row.skillEffect,
    ...(row.nameOptions ?? []), ...(row.skillReports ?? []).flatMap(item => item.skills),
    ...(row.skills ?? []), row.previous, row.next, ...(row.materials ?? []), ...(row.pages ?? []),
  ].join(" ")).includes(term.value));
});
const pageSize = 30;
const limit = ref(pageSize);
watch(term, () => { limit.value = pageSize; });
const numbered = computed(() => results.value.filter(row => row.number).length);
const effects = {
  ウォークプラス: "增加兑换的探索步数",
  ウォータームーブ: "允许在水面移动",
  マグマプロテクション: "减免熔岩地形伤害",
  ポイズンプロテクション: "减免毒地形伤害",
  エンカウントダウン: "降低遇敌率",
  エンカウントアップ: "提高遇敌率",
  エンカウントクローズ: "大幅降低遇敌率",
  ガーディアンキラー: "提高对活动首领的攻击力",
  アンロック: "有概率保留对应门的钥匙",
  ブースト: "增加对应道具获取量",
  登用の達人: "提高武将掉落率",
  疾風の羽織: "额外获得骰子",
};
function describe(skill) {
  if (!skill) return "";
  if (typeof skill === "object") {
    let label = skill.name + (skill.level == null ? "" : "LV" + skill.level);
    if (skill.unlock != null) label += "[+" + skill.unlock + "]";
    if (skill.strength) label += "（" + skill.strength + "）";
    if (skill.steps) return label + " · 兑换时增加 " + skill.steps + " 步";
    if (skill.immune) return label + " · 对应地形伤害无效";
    if (skill.rates) {
      const action = skill.name.endsWith("休息") ? "降低出现率" : skill.name.endsWith("召喚") ? "提高出现率" : "提高生命";
      const sign = skill.name.endsWith("休息") ? -1 : 1;
      const fit = (100 + sign * 5 * skill.level) / 100;
      return label + " · " + action + " · " + Object.entries(skill.rates)
        .map(([attr, rate]) => attr + (rate == null && skill.level >= 1 && skill.level <= 5 ? " 拟合×" + fit : rate == null ? " 待核" : " ×" + rate)).join(" / ");
    }
    skill = label;
  }
  const effect = effects[skill.split(/LV|・/)[0]];
  return effect ? skill + " · " + effect : skill;
}
</script>

<template>
  <details @toggle="expanded = $event.target.open">
    <summary>
      {{ term ? "匹配资料" : "武将资料" }} · 已编号 {{ numbered }} 条 · 原文未编号 {{ results.length - numbered }} 条
    </summary>
    <p class="form-hint">方括号内为觉醒门槛。探索表属性按底色推定。FC2 为早期玩家资料，同号不同形态分列。</p>
    <input v-model="search" type="search" class="form-control" aria-label="查询武将资料" placeholder="图鉴号、武将名、技能或进化素材">
    <button v-if="collectionNo != null && (quest[collectionNo] || fc2.some(row => row.number === Number(collectionNo)))" type="button" class="btn btn-sm btn-outline-primary my-2"
      @click="query = null">查看当前图鉴号 No.{{ collectionNo }}</button>
    <div v-if="expanded">
      <p v-if="!results.length" class="my-2">没有匹配资料</p>
      <template v-for="row in results.slice(0, limit)" :key="row.source + row.name + row.number">
        <Fc2Record v-if="row.source === 'fc2'" :row="row" />
        <article v-else class="border-bottom py-2">
          <a :href="sources[row.source]" target="_blank" rel="noopener noreferrer">
            {{ row.number ? 'No.' + row.number : '' }} {{ row.name }} · {{ row.stars }}星 · {{ row.attribute || "属性待核" }}
          </a>
          <strong v-if="row.slots"> · 加护 {{ row.slots }} 孔</strong>
          <div v-if="row.sourceNo" class="text-warning-emphasis">探索表原记 No.{{ row.sourceNo }}，经确认更正为 No.{{ row.number }}。</div>
          <div v-if="row.skill">常时 · {{ describe(row.skill) }}</div>
          <template v-for="(skill, i) in row.awake" :key="i">
            <div v-if="skill">觉醒 {{ i + 1 }} · {{ describe(skill) }}</div>
          </template>
          <div v-if="row.detail">{{ row.detail }}</div>
        </article>
      </template>
      <button v-if="limit < results.length" type="button" class="btn btn-sm btn-outline-primary my-2"
        @click="limit += pageSize">查看更多（剩余 {{ results.length - limit }} 条）</button>
    </div>
  </details>
</template>
