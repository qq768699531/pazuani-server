import fc2 from "../../../backend/account/fc2.json";
import slots from "../../../backend/account/fc2_slots.json";
import quest from "./quest.json";
import notes from "./notes.json";
import guides from "../../../docs/character_guides.json";
import screens from "../../../docs/character_screens.json";
import icons from "../../../docs/character_icons.json";
import unlisted from "../../../docs/character_unlisted.json";
import matches from "../../../docs/character_post_matches.json";
import portraits from "../../../docs/character_screen_matches.json";
import supplement from "../../../docs/character_supplement.json";
import atlas from "../../../docs/character_atlas.json";
import panels from "../../../docs/character_panels.json";
import posters from "../../../docs/character_posters.json";

export const forum = id => "https://forum.gamer.com.tw/C.php?bsn=23829&snA=" + id;
const guideTitles = { 222: "双六表", 223: "加护表", 224: "合战表" };
const guideMatches = new Set(Object.keys(supplement.guides).map(Number));
const questMatches = new Set([...Object.keys(supplement.quests), ...Object.keys(matches)].map(Number));
for (const row of [...Object.values(posters), ...Object.values(panels)]) {
  if (row.guideNo) guideMatches.add(row.guideNo);
  if (row.questNo) questMatches.add(row.questNo);
}
for (const row of Object.values(atlas)) {
  if (row.collectionNo && quest[row.collectionNo]?.name === row.name) questMatches.add(row.collectionNo);
}

// A shared number does not resolve a different form or a conflicting source.
const linkedScreens = new Set(slots.map(row => row.number));
for (const row of fc2) {
  if (!row.model || row.superseded) continue;
  const names = row.nameOptions ?? [row.name];
  if (names.includes(screens[row.number]?.name)) linkedScreens.add(row.number);
  if (names.includes(guides[row.number]?.name)) guideMatches.add(row.number);
  if (names.includes(quest[row.number]?.name)) questMatches.add(row.number);
  if (screens[row.wikiNumber]?.currentNumber === row.number) linkedScreens.add(row.wikiNumber);
}
function numbered(rows, source) {
  return Object.entries(rows).map(([number, row]) => ({ ...row, number: Number(number), source }));
}
const records = [
  ...numbered(quest, "quest"), ...numbered(guides, "guide"), ...numbered(screens, "screen"),
  ...numbered(icons, "icon"), ...notes.map(row => ({ ...row, source: "notes" })),
  ...unlisted.map(row => ({ ...row, source: "unlisted" })),
];
export const pending = [
  ...fc2.filter(row => !row.model).map(row => ({ ...row, source: "fc2" })),
  ...records.filter(row => {
    if (row.source === "quest") return !row.model && !questMatches.has(row.number);
    if (row.source === "guide") return row.conflict || !guideMatches.has(row.number);
    if (row.source === "screen") return !portraits[row.number] && !linkedScreens.has(row.number);
    return !row.model;
  }),
];

export function forCharacter(number, name) {
  return records.filter(row => row.number ? (row.currentNumber ?? row.number) === Number(number) : row.name === name);
}

export function citations(row) {
  if (row.source === "notes") return [["あらまき · 第 71 回すごろく", "https://note.com/4ramak1/n/nafc99a29647f"]];
  if (row.source === "quest") return [["BGs · 探索表", forum(221)]];
  if (row.sources) return row.sources.map(id => ["BGs · " + guideTitles[id], forum(id)]);
  const label = { icon: "图鉴头像", screen: "武将详情截图", unlisted: "未编号截图" };
  return [["巴哈姆特 · " + label[row.source], row.url ?? forum(row.post)]];
}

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
export function describe(skill) {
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
