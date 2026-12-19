import families from "../../../docs/skill_types.json";
import posters from "../../../docs/character_poster_skills.json";
import urls from "../../../docs/character_poster_urls.json";
import panels from "../../../docs/character_panels.json";
import screens from "../../../docs/character_screens.json";

const aliases = new Map(Object.entries(posters).filter(([, row]) => row.wikiName)
  .map(([name, row]) => [row.wikiName, name]));

function posterUrl(row) {
  return row.image ?? (row.detailModel ? panels[row.detailModel].detailImage : urls[row.poster]);
}

function reference(row, level) {
  const image = row.images?.[level] || screens[row.screens?.[level]]?.image;
  if (image) return {url: image, title: "原图"};
  const page = row.fc2?.[level];
  if (page) return {url: "https://puzani.wiki.fc2.com/wiki/" + encodeURIComponent(page), title: "FC2 · " + page};
  if (row.guide) return {url: "https://forum.gamer.com.tw/C.php?bsn=23829&snA=" + row.guide, title: "攻略表"};
  if (row.famitsu) return {url: "https://app.famitsu.com/20130215_129369/", title: "攻略报道"};
  if (row.post && (!row.levels || row.levels.includes(level))) return {url: row.post, title: "玩家记录"};
}

export function skillSource(name) {
  const label = aliases.get(name) ?? name;
  const family = label.replace(/LV[0-9]+$/, "");
  const row = families[family];
  if (!row?.type) return;
  const level = label.slice(family.length) || "-";
  if (row.unverified) return {url: row.announcement, title: "公告仅列名称", note: "效果与类型待核"};
  const note = row.inferredType ? "类型为测试兼容推定" : "";
  const poster = posters[label];
  if (poster && !poster.inferred) return {url: posterUrl(poster), title: "原图", note};
  const direct = reference(row, level);
  if (direct && !poster) return {...direct, note};

  const base = row.basedOn ? families[row.basedOn] : row;
  const example = poster?.basedOn || base.posterSkill;
  const key = Object.keys(base.images || base.screens || base.fc2 || {})[0] || base.levels?.[0] || "-";
  const url = example ? posterUrl(posters[example]) : reference(base, key)?.url;
  const target = example || (row.basedOn || family) + (key === "-" ? "" : key);
  if (url) return {url, title: "参照 " + target, note: "同类技能推定"};
}
