<script setup>
import { computed } from "vue";
import Fc2Record from "./Fc2Record.vue";
import PortraitMatch from "./PortraitMatch.vue";
import fc2 from "../../../backend/account/fc2.json";
import slots from "../../../backend/account/fc2_slots.json";
import CharacterResearch from "./CharacterResearch.vue";
import references from "./famitsu.json";
import kemodrive from "./kemodrive.json";
import screens from "../../../docs/character_screens.json";
import quest from "./quest.json";
import notes from "./notes.json";
import guides from "../../../docs/character_guides.json";
import artwork from "../../../docs/character_artwork.json";
import matches from "../../../docs/character_post_matches.json";
import panels from "../../../docs/character_panels.json";
import posterUrls from "../../../docs/character_poster_urls.json";
import posterPages from "../../../docs/character_poster_pages.json";
import posterSkills from "../../../docs/character_poster_skills.json";
import variants from "../../../docs/character_variants.json";
import supplement from "../../../docs/character_supplement.json";
import portraitMatches from "../../../docs/character_portrait_matches.json";

const props = defineProps({ number: [Number, String], model: Number, name: String });
const wiki = computed(() => fc2.filter(row => row.number === Number(props.number)));
const primary = computed(() => wiki.value.find(row => !row.ambiguous));
const pairedSlot = computed(() => slots.find(row =>
  row.model === props.model && row.number === Number(props.number)));
const introduction = "https://kemodrive.com/pazani-introduction";
const variant = computed(() => variants[props.model]);
const portrait = computed(() => references[props.model]);
const byBook = computed(() => Object.entries(references).find(([model, row]) =>
  row.number && Number(row.number) === Number(props.number) &&
  (!primary.value || Number(model) === (primary.value.model ?? props.model)))?.[1]);
const reference = computed(() => byBook.value ?? (portrait.value?.number ? null : portrait.value));
const paired = computed(() => references[variant.value?.source]);
const forum = id => "https://forum.gamer.com.tw/C.php?bsn=23829&snA=" + id;
function abilities(row) {
  const labels = (row.skills ?? []).map((label, i) => ({ label, type: i ? "觉醒能力" : "能力" }));
  if (row.otherAbility) labels.push({ label: row.otherAbility, type: "能力" });
  return labels.map(slot => {
    const skill = posterSkills[slot.label.split(" [+")[0].replace(" LV", "LV")];
    const source = skill.inferred ? posterSkills[skill.basedOn] : skill;
    const url = source.image ?? (source.detailModel ? panels[source.detailModel].detailImage : posterUrls[source.poster]);
    return { ...slot, ...skill, url };
  });
}
const cards = computed(() => {
  const { number, model, name } = props;
  const result = [];
  const byNumber = "图鉴号 No." + number;
  const byModel = "立绘候选 · 模型 " + model;
  const screenNumber = primary.value?.screenNo ?? number;
  const screen = screens[screenNumber];
  if (screen && (!primary.value || primary.value.name === screen.name)) {
    result.push({ title: "巴哈姆特 · 武将详情截图", url: forum(screen.post), basis: "截图 No." + screenNumber, row: screen,
      detail: "编号取自画面。属性按头像外框推定，三围不含括号内加成。",
      caution: screen.name ? "" : "截图名称未完整辨认，待核。" });
  }
  for (const [candidate, row] of Object.entries(kemodrive)) {
    if (primary.value && primary.value.name !== row.name) continue;
    const sameModel = Number(candidate) === model;
    if (row.number ? row.number !== Number(number) : !sameModel) continue;
    result.push({ title: row.number ? "ケモドライブ · 图鉴截图" : "ケモドライブ · 进化宣传图",
      url: introduction, basis: row.number ? `${byNumber} · 模型 ${candidate}` : byModel, row,
      detail: row.basis + "属性按立绘描边推定。",
      caution: !row.number ? "宣传图未标图鉴号，保留测试兼容编号。"
        : !sameModel ? "截图立绘与当前模型不同，请核对。" : "" });
  }
  const entry = quest[number];
  const match = matches[number];
  if (entry) {
    result.push({ title: "BGs · 探索表", url: forum(221), basis: byNumber, row: entry,
      detail: "属性按表格底色推定。展开下方「武将资料」可按图鉴号核对技能和觉醒门槛。",
      caution: entry.sourceNo ? `探索表原记 No.${entry.sourceNo}，经确认更正为 No.${number}。`
        : supplement.quests[number] === model && !match ? "立绘按同组角色和进化形态推定。" : "" });
  }
  if (match) {
    result.push({ title: "X · RacjinTweet", url: match.source, basis: byNumber, row: match,
      detail: match.points ? `兑换需 ${match.points} 探索点。配图对应模型 ${match.model}。` : "配图对应候选模型 " + match.model,
      caution: match.model !== model ? "与当前模型不同，立绘待核。" : "" });
  }
  const guide = guides[number];
  for (const id of guide?.sources ?? []) {
    result.push({ title: id === 222 ? "BGs · 双六表" : "BGs · 合战表", url: forum(id),
      basis: byNumber, row: guide, detail: "属性按表格底色推定。技能按常时、觉醒顺序列出。",
      caution: guide.conflict || guide.name !== name ? "同编号资料与当前名称或其他记录有出入，待核。" : "" });
  }
  const extra = supplement.models[model];
  const row = panels[model];
  if (row) {
    const layout = {
      split: row.statsFrom ? "右侧进化后形态，满级数值按版面归属推定。" : "左侧进化前形态，下方列出常时与觉醒能力。",
      shadow: "进化预告，仅按标有星级的形态读取数值。",
      stages: "分阶段展示，按每段星标和角色名读取。",
      card: "独立奖励卡，按本角色的数值栏读取。",
      list: "按海报上的名称与星标核对，未标星级时仅记录名称。",
      boss: "讨伐战首领，仅核对名称与立绘。海报未说明能否获得。",
      ability: "按角色旁的能力标签读取常时与觉醒技能。",
    };
    const poster = posterUrls[row.poster];
    result.push({ title: poster.includes("4gamer.net") ? "4Gamer · 活动海报" : "Racjin · 活动海报",
      url: poster, basis: row.number ? "截图 No." + row.number + " · 模型 " + model : byModel, row,
      detail: layout[row.layout],
      abilities: abilities(row),
      eventPages: Object.keys(posterPages).filter(page => posterPages[page].includes(row.poster)),
      caution: [row.inferredName ? "进化形态名称沿用配对角色，待核。" : "",
        row.inferredAttribute ? "属性按截图配色推定。" : "",
        row.conflictNumber ? "截图 No." + row.conflictNumber + " 与其他资料冲突，未据此改号。" : "",
        row.number && row.number !== Number(number) ? "截图编号与当前图鉴号不同。" : "",
        row.sharedFrom ? "必杀与模型 " + row.sharedFrom + " 共用。" : ""].filter(Boolean).join(" ") });
  }
  for (const [post, group] of Object.entries(artwork)) {
    for (const [title, candidate] of Object.entries(group)) {
      if (candidate !== model) continue;
      const row = extra?.post === post ? extra : { name: title };
      result.push({ title: "X · パズあに设计组", url: "https://x.com/racjin_pazani/status/" + post,
        basis: byModel, row, detail: "按原帖角色名与立绘比对，原帖未标图鉴号。",
        caution: row.provisional ? "原帖使用暂称。" : row.seriesNo ? "星级参照同组 No." + row.seriesNo + " 推定。"
          : row.evolutionStars ? "公告列出进化上限，当前形态星级待核。" : "" });
    }
  }
  for (const row of notes.filter(note => note.name === name)) {
    result.push({ title: "あらまき · 第 71 回すごろく", url: "https://note.com/4ramak1/n/nafc99a29647f",
      basis: "同名笔记", row, detail: row.detail, caution: "原文未标图鉴号，具体形态待核。" });
  }
  for (const card of result) {
    if (card.row.name && card.row.name !== name && card.row !== guide) {
      card.caution = [card.caution, "资料名称与当前武将不同，请核对形态。"].filter(Boolean).join(" ");
    }
  }
  return result;
});
</script>

<template>
  <div class="vstack gap-2 small">
    <Fc2Record v-if="primary" :row="primary" :name="name" :model="model" />
    <Fc2Record v-for="row in wiki.filter(item => item.ambiguous)" :key="row.name" :row="row" :name="name" :model="model" />
    <PortraitMatch v-if="portraitMatches[model]" :match="portraitMatches[model]" :name="name" />
    <p v-if="pairedSlot" class="text-warning-emphasis">
      测试兼容编号 No.{{ pairedSlot.number }} · 按同组普通与闪光版推定，配对模型 {{ pairedSlot.pairedModel }}。
    </p>
    <p v-if="!portraitMatches[model] && !pairedSlot && !reference && !portrait && !paired && !kemodrive[model] && !cards.length && !wiki.length" class="mb-0 text-body-secondary">{{ variant ? "此名称依据立绘推定，暂无直接网页来源。" : "暂无匹配的网页来源。" }}</p>
    <p v-if="portrait?.number && portrait !== byBook" class="mb-0 text-warning-emphasis">
      当前立绘关联的报道标为图鉴 No.{{ portrait.number }}，与本条编号不同。请按报道编号核对。
    </p>
    <p v-if="kemodrive[model]?.number && kemodrive[model].number !== Number(number)" class="mb-0 text-warning-emphasis">
      <a :href="introduction" target="_blank" rel="noopener noreferrer">ケモドライブ截图 ↗</a>
      标为图鉴 No.{{ kemodrive[model].number }}，与当前图鉴号不同。
    </p>
    <article v-if="variant && !reference?.starSupplement" class="border-top pt-2">
      <strong v-if="primary">立绘配对参考 · 以图鉴记录为准</strong>
      <strong v-else>立绘比对 · {{ /[＋+]$/.test(variant.name) ? "普通版" : "闪光版" }}名称推定</strong>
      <div>配对模型 {{ variant.source }} · {{ variant.name }}</div>
      <div v-if="!primary" class="text-body-secondary">两幅立绘的主体一致，闪光和特效不同。仅按加号规则推定名称，星级和 Cost 仍需独立核实。</div>
      <a v-if="kemodrive[variant.source]" class="me-2" :href="introduction" target="_blank" rel="noopener noreferrer">配对武将的图鉴截图 ↗</a>
      <a v-if="paired" :href="`https://app.famitsu.com/${paired.source}/`" target="_blank" rel="noopener noreferrer">配对武将的报道 ↗</a>
      <a v-if="paired?.evolution" href="https://apk.tw/thread-298789-1-1.html" target="_blank" rel="noopener noreferrer"> · 配对武将进化表 ↗</a>
    </article>
    <article v-for="card in cards" :key="card.url + card.basis + card.row.name" class="border-top pt-2">
      <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <a :href="card.url" target="_blank" rel="noopener noreferrer">{{ card.title }} ↗</a>
        <span class="text-body-secondary">{{ card.basis }}</span>
      </div>
      <strong class="d-block my-1">
        {{ card.row.name || (card.row.nameFragment ? "名称片段 · " + card.row.nameFragment : "名称待核") }}
        <span v-if="card.row.stars"> · {{ card.row.stars }} 星</span>
        <span v-if="card.row.attribute"> · {{ card.row.attribute }}</span>
        <span v-if="card.row.cost || card.row.estimatedCost"> · Cost {{ card.row.cost ?? card.row.estimatedCost }}{{ card.row.estimatedCost ? "（推定）" : "" }}</span>
      </strong>
      <template v-if="card.row.image || card.row.detailImage">
        <div>
          等级上限 {{ card.row.maxLevel }} ·
          <a :href="card.row.image || card.row.detailImage" target="_blank" rel="noopener noreferrer">详情截图 ↗</a>
          <span v-if="card.row.awakening">（觉醒 +{{ card.row.awakening }}）</span>
          <template v-if="card.row.maxImage">
            · <a :href="forum(card.row.maxPost)" target="_blank" rel="noopener noreferrer">满级出处 ↗</a>
            · <a :href="card.row.maxImage" target="_blank" rel="noopener noreferrer">满级截图 ↗</a>（觉醒 +{{ card.row.maxAwakening }}）
          </template>
        </div>
        <div v-if="card.row.hp">初始 HP {{ card.row.hp }} · 攻击 {{ card.row.attack }} · 回复 {{ card.row.recovery }}</div>
        <div v-if="card.row.observation">
          Lv{{ card.row.observation.level }} 画面 HP {{ card.row.observation.hp }} · 攻击 {{ card.row.observation.attack }} · 回复 {{ card.row.observation.recovery }}
        </div>
        <div v-if="card.row.firstUnlock">第一觉醒门槛 +{{ card.row.firstUnlock }}</div>
        <div v-if="card.row.awakeNote">{{ card.row.awakeNote }}</div>
      </template>
      <div v-if="card.row.maxAttack">满级 HP {{ card.row.maxHp ?? "待核" }} · 攻击 {{ card.row.maxAttack }} · 回复 {{ card.row.maxRecovery }}</div>
      <div v-if="card.row.special">必杀 · {{ card.row.special }}<span v-if="card.row.power"> · 威力 {{ card.row.power }}%</span></div>
      <template v-if="card.row.layout">
        <div v-if="card.row.nameOptions">名称记录 · {{ card.row.nameOptions.join(" / ") }}</div>
        <div v-if="card.row.noAbility">能力 · 无</div>
        <div v-for="(skill, i) in card.abilities" :key="i" class="my-1">
          <div>{{ skill.type }} · {{ skill.label }}</div>
          <span v-if="skill.inferred" class="text-warning-emphasis">测试兼容推定 · </span>
          <span lang="ja">{{ skill.description }}</span>
          <a v-if="skill.inferred || skill.url !== card.url" :href="skill.url" target="_blank" rel="noopener noreferrer">
            {{ skill.inferred ? "参照 " + skill.basedOn : "说明出处" }} ↗
          </a>
        </div>
        <div v-if="card.row.alternateSkill" class="text-warning-emphasis">截图另列 {{ card.row.alternateSkill }}，与海报不同，待核。</div>
        <div v-if="card.row.appearanceAt">觉醒 +{{ card.row.appearanceAt }} 时{{ card.row.appearanceEffect ?? "改变外观" }}，技能解锁条件另计。</div>
        <div v-if="card.row.questPoints">探索点奖励 · {{ card.row.questPoints }} 点</div>
        <div v-if="card.row.alternatePoster != null" class="text-warning-emphasis">
          <a :href="posterUrls[card.row.alternatePoster]" target="_blank" rel="noopener noreferrer">另一版海报 ↗</a>
          标为 {{ card.row.alternateStars }} 星，版本差异待核。
        </div>
        <a v-for="page in card.eventPages" :key="page" class="me-2" :href="page" target="_blank" rel="noopener noreferrer">
          活动原页{{ card.eventPages.length > 1 ? " · " + page.split("/").at(-2) : "" }} ↗
        </a>
        <a v-if="card.row.officialPost" :href="'https://x.com/RacjinTweet/status/' + card.row.officialPost" target="_blank" rel="noopener noreferrer">官方角色介绍 ↗</a>
        <a v-if="card.row.skillPoster != null" :href="posterUrls[card.row.skillPoster]" target="_blank" rel="noopener noreferrer">能力出处 ↗</a>
      </template>
      <div v-else-if="card.row.skills">{{ card.row.skills.filter(Boolean).join(" / ") }}</div>
      <div v-if="typeof card.row.skill === 'string'">{{ card.row.skill }}</div>
      <div v-if="card.row.slots">加护 {{ card.row.slots }} 孔</div>
      <div class="text-body-secondary mt-1">{{ card.detail }}</div>
      <div v-if="card.caution" class="text-warning-emphasis">{{ card.caution }}</div>
    </article>
    <aside v-if="reference" class="border-top pt-2" aria-label="报道参考">
      <a :href="`https://app.famitsu.com/${reference.source}/`" target="_blank" rel="noopener noreferrer">ファミ通App · {{ reference.source.slice(0, 8) }}</a>
      <a v-if="reference.growthSource" :href="reference.growthSource" target="_blank" rel="noopener noreferrer"> · 满级出处 ↗</a>
      <a v-if="reference.artSource" :href="`https://app.famitsu.com/${reference.artSource}/`" target="_blank" rel="noopener noreferrer"> · 配图</a>
      <a v-if="reference.tactics" href="https://app.famitsu.com/20130214_128894/" target="_blank" rel="noopener noreferrer"> · 必杀攻略</a>
      <a v-if="reference.formation" href="https://app.famitsu.com/20130219_131331/" target="_blank" rel="noopener noreferrer"> · 编队截图</a>
      <a v-if="reference.evolution" href="https://apk.tw/thread-298789-1-1.html" target="_blank" rel="noopener noreferrer"> · 进化表</a>
      <a v-for="page in reference.playerPages" :key="page" :href="`https://apk.tw/thread-123515-${page}-1.html`" target="_blank" rel="noopener noreferrer"> · 玩家记录（第 {{ page }} 页）</a>
      <strong class="d-block my-1">{{ reference.name }}</strong>
      <div v-if="reference.name !== name" class="text-warning-emphasis">报道名称与当前武将不同，请核对形态。</div>
      <div v-if="reference.number">旧图鉴 No.{{ reference.number }} · 按图鉴号匹配</div>
      <div v-else class="text-warning-emphasis">原资料未标图鉴号，仅按立绘推定关联，待核。</div>
      <div v-if="reference.basis" class="text-body-secondary">{{ reference.basis }}</div>
      <div v-if="reference.compat" class="text-warning-emphasis">测试兼容命名，按五色立绘与攻略通称推定。技能中的「～」表示目标属性未确认。</div>
      {{ reference.attribute }}{{ reference.inferred ? "（按配色推定）" : "" }} · {{ reference.stars ? reference.stars + "星" : "星级未知" }}
      <span v-if="reference.cost != null"> · Cost {{ reference.cost }}</span>
      <span v-if="reference.maxLevel != null"> · 等级上限 {{ reference.maxLevel }}</span>
      <div v-if="reference.hp != null">初始 HP {{ reference.hp }} · 攻击 {{ reference.attack }} · 回复 {{ reference.recovery }}</div>
      <div v-if="reference.maxHp">满级 HP {{ reference.maxHp }} · 攻击 {{ reference.maxAttack }} · 回复 {{ reference.maxRecovery }}</div>
      <div v-if="reference.skill">常时 · {{ reference.skill.name }}{{ reference.skill.level ? "LV" + reference.skill.level : "" }} · {{ reference.skill.description }}
        <span v-if="reference.skill.leaderBonus">主将攻击 +{{ reference.skill.leaderBonus }}%
          <a v-if="reference.skill.rateSource !== reference.source" :href="`https://app.famitsu.com/${reference.skill.rateSource}/`" target="_blank" rel="noopener noreferrer">倍率截图 ↗</a>
        </span>
        <span v-if="reference.skill.turns">延迟 {{ reference.skill.turns }} 回合</span>
        <span v-if="reference.skill.grade">（{{ reference.skill.grade }}）</span></div>
      <div v-if="reference.special">必杀 · {{ reference.special }}（em_geo {{ reference.geo }}）{{ reference.specialText }}</div>
      <div v-if="reference.power">报道威力 {{ reference.power }}%</div>
      <div v-if="reference.hp == null && reference.maxHp != null" class="text-warning-emphasis">仅确认满级数值，初始数值待核。</div>
      <div v-else-if="reference.hp != null && !reference.maxHp" class="text-warning-emphasis">本篇未列满级数值，补充依据见图鉴和成长数值。</div>
    </aside>
    <CharacterResearch :collection-no="number" />
  </div>
</template>
