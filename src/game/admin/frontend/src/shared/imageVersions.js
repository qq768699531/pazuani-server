import { shallowReactive } from "vue";

const versions = shallowReactive({});
const models = shallowReactive({});

export async function loadImageVersions() {
  const link = document.getElementById("image-versions");
  if (!link) return;
  const response = await fetch(link.href);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const {characters, ...images} = await response.json();
  Object.assign(models, characters);
  Object.assign(versions, images);
}

export function setCharacterModel(id, model) {
  models[id] = model;
}

export function imageURL(src) {
  if (!src || !versions.avatar) return src;
  const art = src.match(/^\/admin\/api\/(characters|resources\/model)\/(\d+)\/(avatar|portrait)$/);
  const icon = src.match(/^\/admin\/api\/attribute-icons\/(\d+)$/);
  const special = src.match(/^\/admin\/api\/special-types\/(\d+)\/icon\?attribute=(-?\d+)$/);
  let version;
  if (art) {
    const model = art[1] === "characters" ? models[art[2]] : art[2];
    version = versions[art[3]][model];
  } else if (icon) {
    version = versions.attribute[icon[1]];
  } else if (special) {
    const value = Number(special[2]);
    version = versions.special[`${special[1]}:${value >= 0 && value < 5 ? value : -1}`];
  }
  return version ? `${src}${src.includes("?") ? "&" : "?"}v=${version}` : src;
}
