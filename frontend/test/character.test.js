import { afterEach, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { mount, flushPromises } from "@vue/test-utils";
import CharacterSources from "../src/characters/CharacterSources.vue";
import CharacterResearch from "../src/characters/CharacterResearch.vue";
import CharacterEditor from "../src/characters/CharacterEditor.vue";
import { createAdmin } from "../src/context.js";

const bootstrapCss = readFileSync(
  resolve(import.meta.dirname, "../node_modules/bootstrap/dist/css/bootstrap.min.css"), "utf8");
const cleanups = [];
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  while (cleanups.length) cleanups.pop()();
});

function installBootstrapCss() {
  const style = document.createElement("style");
  style.textContent = bootstrapCss;
  document.head.append(style);
  cleanups.push(() => style.remove());
}
function mountAttached(component, options) {
  const container = document.createElement("div");
  document.body.append(container);
  const wrapper = mount(component, {...options, attachTo: container});
  cleanups.push(() => { wrapper.unmount(); container.remove(); });
  return wrapper;
}
const shown = (wrapper, selector) =>
  window.getComputedStyle(wrapper.find(selector).element).display !== "none";

it("previews both costume images without saving or changing the base model", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async path => ({
    id: Number(path.split("/").at(-1)), name: "Test", model_id: 530, attribute: 0,
    costume_model_id: path.endsWith("/1") ? 300530 : null,
    stars: [], skill_ids: {}, skill_choices: [], special_types: [], special: {},
  }));
  const wrapper = mount(CharacterEditor, {props: {id: 1}, global: {provide: {admin}}});
  await flushPromises();
  const toggle = wrapper.get('[aria-label="换装预览"]');
  const sources = () => [".model-preview img", "#avatar img"].map(selector => wrapper.get(selector).attributes("src"));
  const base = sources();
  await toggle.setValue(true);
  expect(sources()).toEqual(["portrait", "avatar"].map(part => `/admin/api/resources/model/300530/${part}`));
  await toggle.setValue(false);
  expect(sources()).toEqual(base);
  await toggle.setValue(true);
  expect(admin.queue.pending()).toBeFalsy();
  await wrapper.setProps({id: 2});
  await flushPromises();
  expect(wrapper.find('[aria-label="换装预览"]').exists()).toBe(false);
  expect(sources()[0]).toContain("/characters/2/portrait");
  wrapper.unmount();
});

it("saves all twenty special types and other edited fields, then reloads them", async () => {
  vi.useFakeTimers();
  const state = {
    id: 1, model_id: 1, name: "Original", star_id: 1, star_level: 1, revision: "r0",
    attribute: 0, collection_no: 1,
    stars: [{star_id: 1, star_level: 1}, {star_id: 0, star_level: 2}],
    skill_ids: {em_cnat: 2000, em_cnat2: 2000, em_cnat3: 2000, em_cnat4: 2000},
    skill_choices: [{id: 2000, name: "A", type_index: 55, selectable: true},
      {id: 2001, name: "B", type_index: 56, selectable: true}],
    special_types: Array.from({length: 20}, (_, i) => i),
    special: {em_geo: 100, em_spatname: "Local", em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0},
  };
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options?.method !== "POST") return {ok: true, json: async () => structuredClone(state)};
    const change = JSON.parse(options.body).changes[0];
    writes.push(change);
    if (change.expected !== state.revision) return {ok: false, json: async () => ({error: "conflict"})};
    for (const key of ["name", "attribute", "star_id", "collection_no"]) if (key in change) state[key] = change[key];
    for (let i = 1; i <= 4; i++) if (`skill_${i}` in change) state.skill_ids[["em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"][i - 1]] = change[`skill_${i}`];
    Object.assign(state.special, change.special);
    state.revision = `r${writes.length}`;
    return {ok: true, json: async () => ({revisions: {"1": state.revision}})};
  }));
  const admin = createAdmin();
  const mountEditor = () => mount(CharacterEditor, {props: {id: 1}, global: {provide: {admin}}});
  const wrapper = mountEditor();
  await flushPromises();
  expect(wrapper.findAll('input[name="special"]')).toHaveLength(20);
  expect(wrapper.text()).not.toMatch(/星级\s*ID|自动保存|切换标签/);
  const stars = wrapper.find("select");
  expect(stars.findAll("option").map(option => option.text())).toEqual(["1星", "2星"]);
  await stars.setValue("0");
  await wrapper.find('input[maxlength="100"]').setValue("Edited");
  await wrapper.findAll('input[type="number"]')[0].setValue("90000");
  await wrapper.find('input[name="attribute"][value="3"]').setValue();
  await wrapper.findAll("select")[4].setValue("2001");
  await wrapper.findAll('input[type="number"]')[1].setValue("4");
  for (let index = 0; index < 20; index++) {
    await wrapper.find(`input[name="special"][value="${index + 1}"]`).setValue();
    await vi.advanceTimersByTimeAsync(5000);
  }
  expect(writes).toHaveLength(20);
  expect(state.special.em_geo).toBe(20);
  expect(state.special.em_spattribute).toBe(4);
  expect(state.skill_ids.em_cnat4).toBe(2001);
  expect(state.attribute).toBe(3);
  expect(state.star_id).toBe(0);
  expect(state.name).toBe("Edited");
  expect(state.collection_no).toBe(90000);
  wrapper.unmount();
  const reopened = mountEditor();
  await flushPromises();
  expect(reopened.find('input[maxlength="100"]').element.value).toBe("Edited");
  expect(reopened.find('input[name="special"][value="20"]').element.checked).toBe(true);
  expect(reopened.findAll('input[type="number"]')[0].element.value).toBe("90000");
  expect(reopened.find("#collection-visible").exists()).toBe(false);
  reopened.unmount();
  vi.unstubAllGlobals();
});

function tabbedState() {
  return {
    id: 1, model_id: 1, name: "Original", star_id: 1, star_level: 1, revision: "r0",
    attribute: 0, collection_no: 1,
    stars: [{star_id: 1, star_level: 1}],
    skill_ids: {em_cnat: 2000, em_cnat2: 2000, em_cnat3: 2000, em_cnat4: 2000},
    skill_choices: [{id: 2000, name: "A", type_index: 55, selectable: true}],
    special_types: [0, 1],
    special_rules: [{name: "兜割", shape: ["#."], rate: 1, ids: [1]}],
    special: {em_geo: 1, em_spatname: "Special", em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0},
    statistics: {em_hpmini: "1", em_hpmax: "2", em_atmini: "3", em_atmax: "4",
      em_remini: "5", em_remax: "6", em_hprate: "1.0", em_atrate: "1.0",
      em_rerate: "1.0", em_defrate: "1.0", em_maxlv: "10"},
    statistics_revision: "s0",
    initial_values: {model_id: "1", hp_up: "0", atk_up: "0", rec_up: "0", lv: "0", cost: "0"},
    initial_revision: "i0", awake_model_id: 0, copy_revision: "copy",
  };
}

it("groups detail editing into visible tabs and keeps unsaved form and nested child edits across tab switches", async () => {
  vi.useFakeTimers();
  installBootstrapCss();
  const state = tabbedState();
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options?.method !== "POST") return {ok: true, json: async () => structuredClone(state)};
    const body = JSON.parse(options.body);
    writes.push({path, body});
    if (path.endsWith("character-statistics")) {
      state.statistics = {...state.statistics, ...body.changes};
      state.statistics_revision = "s1";
      return {ok: true, json: async () => ({values: state.statistics, revision: "s1"})};
    }
    if (path.endsWith("character-initial-values")) {
      state.initial_values = {...state.initial_values, ...body.changes};
      state.initial_revision = "i1";
      return {ok: true, json: async () => ({values: state.initial_values, revision: "i1"})};
    }
    state.revision = "r1";
    return {ok: true, json: async () => ({revisions: {"1": "r1"}})};
  }));
  const wrapper = mountAttached(CharacterEditor, {props: {id: 1}, global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  const tabs = wrapper.findAll('.detail-tabs [role="tab"]');
  expect(tabs.map(tab => tab.text())).toEqual(["基础信息", "技能", "必杀", "成长数值", "模型", "觉醒", "来源依据"]);
  expect(wrapper.find("#detail-panel-basic").classes()).toContain("active");
  expect(shown(wrapper, "#detail-panel-basic")).toBe(true);
  expect(shown(wrapper, "#detail-panel-special")).toBe(false);
  expect(shown(wrapper, "#detail-panel-growth")).toBe(false);
  expect(shown(wrapper, "#detail-panel-awakening")).toBe(false);
  expect(shown(wrapper, "#detail-panel-skills")).toBe(false);
  expect(wrapper.find('img[alt="角色大立绘"]').attributes("src")).toBe("/admin/api/characters/1/portrait");
  expect(wrapper.find('#avatar img').attributes("src")).toBe("/admin/api/characters/1/avatar");
  expect(wrapper.find('#special-icon img').attributes("src")).toBe("/admin/api/special-types/0/icon?attribute=0");

  expect(wrapper.findAll("#detail-panel-basic input[name='attribute']")).toHaveLength(5);
  expect(wrapper.findAll("#detail-panel-basic input[name='attribute']").map(input => input.attributes("aria-label")))
    .toEqual(["FLAME", "ICE", "STORM", "HOLY", "MAGIC"]);
  expect(wrapper.findAll("#detail-panel-basic .attribute-icon img").map(image => image.attributes("src")))
    .toEqual(Array.from({length: 5}, (_, index) => `/admin/api/attribute-icons/${index}`));
  expect(wrapper.find(".attribute-badge img").attributes("src")).toBe("/admin/api/attribute-icons/0");
  expect(wrapper.find(".attribute-badge img").attributes("alt")).toBe("属性 FLAME");
  expect(wrapper.find(".attribute-badge").text()).toBe("");
  expect(wrapper.findAll("#detail-panel-basic select")).toHaveLength(1);
  await wrapper.find('input[maxlength="100"]').setValue("Draft");
  expect(wrapper.find(".character-identity h2").text()).toBe("Draft");

  await tabs[1].trigger("click");
  expect(shown(wrapper, "#detail-panel-skills")).toBe(true);
  expect(wrapper.findAll("#detail-panel-skills select")).toHaveLength(4);
  expect(wrapper.findComponent(CharacterResearch).exists()).toBe(false);
  expect(wrapper.get("#detail-panel-skills").text()).not.toMatch(/武将资料|拟合/);
  expect(shown(wrapper, "#detail-panel-special")).toBe(false);
  expect(wrapper.text()).not.toMatch(/复制武将|确认新增|■|□/);
  await tabs[2].trigger("click");
  expect(wrapper.find("#detail-panel-special").classes()).toContain("active");
  expect(shown(wrapper, "#detail-panel-special")).toBe(true);
  expect(shown(wrapper, "#detail-panel-basic")).toBe(false);
  expect(wrapper.findAll("#detail-panel-special input[name='special']")).toHaveLength(2);
  expect(wrapper.findAll("#detail-panel-special input[type='number']")).toHaveLength(4);
  await wrapper.find("#detail-panel-special input[type='number']").setValue("7");

  await tabs[3].trigger("click");
  expect(wrapper.find("#detail-panel-growth").classes()).toContain("active");
  expect(shown(wrapper, "#detail-panel-growth")).toBe(true);
  expect(shown(wrapper, "#detail-panel-special")).toBe(false);
  const growth = wrapper.findAll("#detail-panel-growth input");
  expect(growth).toHaveLength(12);
  await growth[11].setValue("21");
  await wrapper.find("#detail-panel-growth input").setValue("9");

  await tabs[4].trigger("click");
  expect(shown(wrapper, "#detail-panel-model")).toBe(true);
  expect(shown(wrapper, "#detail-panel-awakening")).toBe(false);
  expect(wrapper.get("#detail-panel-model").text()).not.toContain("生命加成");
  await wrapper.get("#detail-panel-model input").setValue("21");
  await tabs[5].trigger("click");
  expect(shown(wrapper, "#detail-panel-model")).toBe(false);
  expect(wrapper.find("#detail-panel-awakening").classes()).toContain("active");
  expect(shown(wrapper, "#detail-panel-awakening")).toBe(true);
  expect(shown(wrapper, "#detail-panel-growth")).toBe(false);
  expect(wrapper.get("#detail-panel-awakening").text()).not.toContain("模型");
  expect(wrapper.findAll("#detail-panel-awakening input")).toHaveLength(5);
  await wrapper.get("#detail-panel-awakening input").setValue("3");

  await tabs[0].trigger("click");
  expect(shown(wrapper, "#detail-panel-basic")).toBe(true);
  expect(wrapper.find('input[maxlength="100"]').element.value).toBe("Draft");
  await tabs[2].trigger("click");
  expect(wrapper.find("#detail-panel-special input[type='number']").element.value).toBe("7");
  await tabs[3].trigger("click");
  expect(wrapper.find("#detail-panel-growth input").element.value).toBe("9");
  await tabs[4].trigger("click");
  expect(wrapper.get("#detail-panel-model input").element.value).toBe("21");
  await tabs[5].trigger("click");
  expect(wrapper.get("#detail-panel-awakening input").element.value).toBe("3");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes.find(write => write.path.endsWith("/characters")).body).toEqual({
    changes: [{id: 1, expected: "r0", name: "Draft", special: {em_spattribute: 7}}],
  });
  expect(writes.find(write => write.path.endsWith("character-statistics")).body).toEqual({
    id: 1, changes: {em_hpmini: "9", cost: "21"}, expected: "s0",
  });
  expect(writes.find(write => write.path.endsWith("character-initial-values")).body).toEqual({
    id: 1, changes: {model_id: "21", hp_up: "3"}, expected: "i0",
  });
  expect(writes.some(write => write.path.endsWith("character-copy") || write.path.endsWith("character-delete"))).toBe(false);
});

it("shows validation and conflict errors in the current tab, keeps the draft, and retries after five seconds", async () => {
  vi.useFakeTimers();
  installBootstrapCss();
  const state = tabbedState();
  const writes = [];
  let attempts = 0;
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (options?.method !== "POST") return {ok: true, json: async () => structuredClone(state)};
    const body = JSON.parse(options.body);
    writes.push(body);
    attempts++;
    if (attempts === 1) return {ok: false, json: async () => ({error: "revision conflict"})};
    state.revision = `r${attempts}`;
    return {ok: true, json: async () => ({revisions: {"1": state.revision}})};
  }));
  const admin = createAdmin();
  const wrapper = mountAttached(CharacterEditor, {props: {id: 1}, global: {provide: {admin}}});
  await flushPromises();
  const tabs = wrapper.findAll('.detail-tabs [role="tab"]');
  await tabs[2].trigger("click");
  expect(shown(wrapper, "#detail-panel-special")).toBe(true);
  const grace = wrapper.find('#detail-panel-special input[placeholder="未配置"]');
  await grace.setValue("-1");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes).toHaveLength(0);
  expect(admin.status.value).toContain("加护槽上限超出范围");
  expect(grace.element.value).toBe("-1");
  expect(admin.queue.pending()).toBe(true);

  await grace.setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes).toEqual([{changes: [{id: 1, expected: "r0", grace_max: 2}]}]);
  expect(admin.status.value).toContain("revision conflict");
  expect(grace.element.value).toBe("2");
  expect(admin.queue.pending()).toBe(true);

  await tabs[0].trigger("click");
  expect(shown(wrapper, "#detail-panel-basic")).toBe(true);
  await tabs[2].trigger("click");
  expect(grace.element.value).toBe("2");

  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes).toEqual([
    {changes: [{id: 1, expected: "r0", grace_max: 2}]},
    {changes: [{id: 1, expected: "r0", grace_max: 2}]},
  ]);
  expect(admin.status.value).toBe("已保存");
  expect(admin.queue.pending()).toBe(false);
});

it("counts only unresolved records, including distinct forms with the same number", async () => {
  const wrapper = mountAttached(CharacterResearch);
  const summary = () => wrapper.get("summary").text();
  const initial = summary();
  expect(initial).toMatch(/^武将资料 · 仅未匹配 · 已编号 \d+ 条 · 原文未编号 \d+ 条$/);
  for (const [term, numbered, unnumbered] of [
    ["No.5382", 0, 0], ["No.1395", 1, 0], ["No.1026", 2, 0], ["岡崎城主", 1, 1],
  ]) {
    await wrapper.get("input").setValue(term);
    expect(summary()).toBe(`武将资料 · 仅未匹配 · 已编号 ${numbered} 条 · 原文未编号 ${unnumbered} 条`);
  }
  await wrapper.get("input").setValue("");
  expect(summary()).toBe(initial);
});

it("matches printed Famitsu numbers even when artwork and book number differ", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({...tabbedState(), id: 574, model_id: 574, collection_no: 530}));
  const wrapper = mountAttached(CharacterEditor, {props: {id: 574}, global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.find("#detail-panel-basic aside").exists()).toBe(false);
  await wrapper.get("#detail-tab-sources").trigger("click");
  const reference = wrapper.get("#detail-panel-sources aside");
  expect(wrapper.get("#detail-panel-sources").text()).not.toContain("以下为网页资料");
  expect(wrapper.get("#detail-panel-sources details").findAll("article")).toHaveLength(0);
  wrapper.get("details").element.open = true;
  await wrapper.get("details").trigger("toggle");
  expect(reference.get("a").attributes("href")).toBe("https://app.famitsu.com/20130219_131331/");
  expect(reference.text()).toContain("炎の召喚LV2");
  expect(reference.text()).toContain("空烈陣");
  await wrapper.get('input[aria-label="查询武将资料"]').setValue("No.5382");
  expect(wrapper.get("details").text()).toContain("没有符合条件的未匹配资料");
  await wrapper.get('input[aria-label="查询武将资料"]').setValue("岡崎城主");
  expect(wrapper.get("details").text()).toContain("加护 2 孔");
  expect(reference.text()).toContain("甲山の猛虎・飯富虎昌");
  expect(reference.text()).toContain("初始 HP 1324 · 攻击 1352 · 回复 95");
  expect(wrapper.get('input[maxlength="100"]').element.value).toBe("Original");
  expect(admin.queue.pending()).toBe(false);
  admin.request.mockResolvedValue({...tabbedState(), id: 530, model_id: 530, collection_no: 486});
  await wrapper.setProps({id: 530});
  await flushPromises();
  expect(wrapper.find("aside").exists()).toBe(false);
  expect(wrapper.text()).toContain("与本条编号不同");
  expect(wrapper.text()).toContain("FC2 Wiki · No.486");
  expect(wrapper.text()).toContain("初始 HP 1324");
  expect(wrapper.find('a[href*="20130219_131331"]').exists()).toBe(false);
});

it("separates numbered sources, portrait estimates, conflicts and missing evidence", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 5382, model: 8107, name: "炭鉱夫・龍造寺隆信" } });
  expect(panel.text()).toContain("探索表");
  expect(panel.text()).toContain("图鉴号 No.5382");
  expect(panel.findAll("a").map(a => a.attributes("href"))).toContain("https://x.com/RacjinTweet/status/1374906388711940096");
  await panel.setProps({ number: 4626, model: 5255 });
  expect(panel.text()).toContain("有出入");
  expect(panel.text()).toContain("Cost 23（推定）");
  expect(panel.text()).toContain("探索表");
  expect(panel.text()).not.toContain("No.5382");
  await panel.setProps({ number: 3686, model: 4644, name: "建礼門院" });
  expect(panel.text()).toContain("设计组");
  expect(panel.text()).toContain("同名笔记");
  expect(panel.findAll("a").every(link => link.attributes("rel") === "noopener noreferrer")).toBe(true);
  await panel.setProps({ number: 0, model: 0, name: "Unknown" });
  expect(panel.text()).toContain("暂无匹配的网页来源");
  expect(panel.find("a").exists()).toBe(false);
});

it("shows the submitted quest card separately from the design team post", () => {
  const panel = mountAttached(CharacterSources, { props: { number: 4625, model: 7460, name: "傭兵・本多忠勝" } });
  const reward = panel.findAll("article").find(item => item.text().includes("RacjinTweet"));
  expect(reward.get("a").attributes("href")).toBe("https://x.com/RacjinTweet/status/1194076114479652864");
  expect(reward.text()).toContain("Cost 24");
  expect(reward.text()).toContain("满级 HP 2781 · 攻击 3002 · 回复 291");
  expect(reward.text()).toContain("地獄激");
  expect(panel.text()).toContain("设计组");
  expect(panel.text()).not.toContain("立绘按同组角色和进化形态推定");
});

it("distinguishes Kemodrive book numbers from model-only poster matches", async () => {
  const url = "https://kemodrive.com/pazani-introduction";
  const panel = mountAttached(CharacterSources, { props: { number: "160", model: 180, name: "征夷大将軍・徳川家康" } });
  expect(panel.get("article a").attributes("href")).toBe(url);
  expect(panel.find('article a[href*="puzani.wiki.fc2.com"]').exists()).toBe(true);
  expect(panel.text()).toContain("图鉴号 No.160 · 模型 180");
  expect(panel.text()).not.toContain("与当前图鉴号不同");
  expect(panel.get("aside").text()).toContain("Cost 22");
  await panel.setProps({ number: 903, model: 1045, name: "島津家当主・島津貴久" });
  expect(panel.text()).toContain("标为图鉴 No.1097");
  expect(panel.text()).toContain("与当前图鉴号不同");
  await panel.setProps({ number: 1097, model: 1045, name: "島津家当主・島津貴久" });
  expect(panel.get("article a").attributes("href")).toBe(url);
  expect(panel.text()).toContain("图鉴号 No.1097 · 模型 1045");
  expect(panel.text()).toContain("FC2 原记 No.1101，编号以游戏截图为准");
  expect(panel.text()).not.toContain("小嵐の柿崎景家");
  await panel.setProps({ number: 1097, model: 1248, name: "Character 1248" });
  expect(panel.text()).toContain("当前模型不同");
  await panel.setProps({ number: 921, model: 1207, name: "剣聖・上泉伊勢守信綱" });
  expect(panel.get("article a").attributes("href")).toBe(url);
  expect(panel.text()).toContain("图鉴号 No.921 · 模型 1207");
  expect(panel.text()).toContain("FC2 原记 No.925，编号以游戏截图为准");
  expect(panel.text()).not.toContain("南海坊天海");
  await panel.setProps({ number: 4465, model: 7092, name: "新・遠江守・伊達秀宗" });
  expect(panel.text()).toContain("宣传图未标图鉴号");
  expect(panel.text()).not.toContain("No.4465");
  await panel.setProps({ number: 910, model: 1052, name: "島津家当主・島津貴久＋" });
  expect(panel.text()).toContain("No.910 吉弘鑑理");
  expect(panel.text()).toContain("立绘配对参考 · 以图鉴记录为准");
  expect(panel.text()).not.toContain("No.1097");
});

it("explains visual name inference without attributing the other form's stats", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 0, model: 554 } });
  expect(panel.text()).toContain("闪光版名称推定");
  expect(panel.text()).toContain("配对模型 530");
  expect(panel.text()).not.toContain("Cost 21");
  await panel.setProps({ model: 3996 });
  expect(panel.text()).toContain("普通版名称推定");
  expect(panel.text()).toContain("楠木正行+");
});

it("links each poster to its actual event and distinguishes alternate versions", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 999, model: 5129, name: "ピョン吉" } });
  const links = () => panel.findAll("article a").map(a => a.attributes("href"));
  const base = "https://www.racjin.co.jp/pazani/chara/";
  expect(links()).toContain(base + "dokonjou_kaeru/do_kaeru_login.jpg");
  expect(panel.get("article strong").text()).toMatch(/ピョン吉\s+· 4 星/);
  expect(panel.text()).not.toContain("武者ピョン吉");
  await panel.setProps({ model: 5091, name: "武者パックマン" });
  expect(links()).toContain(base + "NAMCO_Wagyan/index.html");
  expect(links()).toContain(base + "NAMCO_PACKMAN/index.html");
  expect(links()).toContain(base + "NAMCO_PACKMAN/bannamu01_Pacman_main.jpg");
  await panel.setProps({ model: 5097, name: "獣音ロウ-TS2S" });
  expect(panel.get("article strong").text()).toMatch(/獣音ロウ-TS2S\s+· 5 星/);
  expect(panel.text()).toContain("标为 4 星");
  expect(links()).toContain(base + "UTAU/UTAU_main2.jpg");
  expect(links()).toContain(base + "UTAU/gacha_sengoku_UTAU_Sugoroku_main.jpg");
  await panel.setProps({ model: 5265 });
  expect(panel.text()).toContain("觉醒 +31 时发光");
  await panel.setProps({ model: 100111, name: "クロネコ" });
  expect(panel.text()).toContain("讨伐战首领");
  expect(panel.text()).not.toContain("0 星");
});

it("shows poster descriptions and distinguishes inferred levels and disputed book numbers", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 4282, model: 5285, name: "カプセル徳川家康" } });
  expect(panel.text()).toContain("满级 HP 2061 · 攻击 2135 · 回复 253");
  expect(panel.text()).toContain("觉醒能力 · 二五式・聖連激の達人 LV1");
  expect(panel.text()).toContain("5連激で最大");
  await panel.setProps({ model: 3957 });
  expect(panel.text()).toContain("だるまのドロップ率を高める（極）");
  expect(panel.find('a[href$="d2c6321a79b5b132caf11e7f3531a156.PNG"]').exists()).toBe(true);
  await panel.setProps({ model: 5175 });
  expect(panel.text()).toContain("测试兼容推定");
  await panel.setProps({ model: 5273, number: 5155, name: "小松美羽・狛犬画" });
  expect(panel.text()).toContain("初始 HP 735 · 攻击 768 · 回复 256");
  expect(panel.text()).not.toContain("满级 HP");
  expect(panel.find('a[href$="20201023006/SS/005.jpg"]').exists()).toBe(true);
  await panel.setProps({ model: 5240 });
  expect(panel.text()).toContain("截图 No.4475 与其他资料冲突");
});

it("keeps pre-evolution abilities separate from evolved stats and shares the special", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 0, model: 4793, name: "３年・宮本伊織" } });
  expect(panel.text()).toContain("觉醒能力 · 嵐の召喚");
  expect(panel.text()).not.toContain("1923");
  expect(panel.text()).toContain("必杀 · 極楽激");
  await panel.setProps({ model: 4794 });
  expect(panel.text()).toContain("能力 · 神気血気・嵐 LV2");
  expect(panel.text()).toContain("满级 HP 1923 · 攻击 2133 · 回复 1043");
  expect(panel.text()).toContain("必杀 · 極楽激");
  expect(panel.text()).not.toContain("嵐の召喚");
});

it("distinguishes printed Famitsu numbers from unnumbered ranking rewards and battle art", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 733, model: 5005, name: "武者ふなっしー" } });
  expect(panel.get("aside a").attributes("href")).toBe("https://app.famitsu.com/20130325_145487/");
  expect(panel.text()).toContain("旧图鉴 No.733");
  expect(panel.text()).toContain("满级 HP 674 · 攻击 574 · 回复 274");
  await panel.setProps({ number: 566, model: 610, name: "胤舜＋" });
  expect(panel.text()).toContain("按卡面「胤舜」");
  expect(panel.text()).toContain("鋼鉄の槍");
  expect(panel.text()).not.toContain("旧图鉴 No.");
  await panel.setProps({ number: 7322, model: 100038, name: "すまきふなっしー" });
  expect(panel.text()).toContain("讨伐战首领");
  expect(panel.text()).not.toContain("满级 HP");
  await panel.setProps({ model: 733 });
  expect(panel.find("aside").exists()).toBe(false);
});

it("keeps early Famitsu artwork separate from the max-level screen and player reports", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 164, model: 164, name: "乱世の魔王・織田信長" } });
  expect(panel.find("aside").exists()).toBe(false);
  await panel.setProps({ number: 144, model: 144 });
  expect(panel.get("aside a").attributes("href")).toBe("https://app.famitsu.com/20130213_128457/");
  expect(panel.text()).toContain("旧图鉴 No.144");
  expect(panel.text()).toContain("主将攻击 +25%");
  expect(panel.text()).toContain("满级 HP 3638");
  expect(panel.text()).toContain("初始数值待核");
  await panel.setProps({ number: 163, model: 163, name: "織田信長" });
  expect(panel.text()).not.toContain("3638");
  expect(panel.text()).toContain("神荒れ");
  await panel.setProps({ number: 179, model: 179, name: "徳川家康" });
  expect(panel.text()).toContain("Cost 18");
  expect(panel.text()).not.toContain("等级上限");
  expect(panel.text()).toContain("玩家记录");
  await panel.setProps({ number: 400, model: 444, name: "乱世の魔王・織田信長＋" });
  expect(panel.text()).toContain("配对武将的报道");
  expect(panel.text()).not.toContain("3638");
  expect(panel.find("img").exists()).toBe(false);
});

it("keeps level observations, awakening and numbered screenshots separate from model guesses", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: "2681", model: 3380, name: "兼続" } });
  expect(panel.text()).toContain("初始 HP 1975 · 攻击 1485 · 回复 138");
  expect(panel.text()).toContain("满级 HP 3397 · 攻击 2749 · 回复 217");
  expect(panel.text()).toContain("觉醒 +30");
  expect(panel.text()).toContain("有出入");
  expect(panel.findAll("a").some(a => a.attributes("href").endsWith("snA=74"))).toBe(true);
  await panel.setProps({ number: 3925, model: 4910 });
  expect(panel.text()).toContain("Lv30 画面 HP 1653");
  expect(panel.text()).not.toContain("初始 HP");
  expect(panel.text()).not.toContain("满级 HP");
  await panel.setProps({ number: 373, model: 413 });
  expect(panel.text()).not.toContain("高坂昌信＋");
  await panel.setProps({ number: 333, model: 373 });
  expect(panel.text()).toContain("原资料未标图鉴号");
});

it("uses FC2 book numbers independently of artwork and keeps ambiguous evidence separate", async () => {
  const panel = mountAttached(CharacterSources, { props: { number: 144, model: 164, name: "乱世の魔王・織田信長" } });
  expect(panel.text()).toContain("FC2 Wiki · No.144 乱世の魔王・織田信長");
  expect(panel.text()).toContain("魔の神酒 ×2");
  expect(panel.text()).toContain("追撃の達人LV2 [+12]");
  expect(panel.text()).toContain("追撃の達人LV3");
  expect(decodeURIComponent(panel.get('a[href*="puzani.wiki.fc2.com"]').attributes("href")))
    .toContain("/wiki/武将No.121～180");
  await panel.setProps({ number: 115, model: 115, name: "白上忍" });
  expect(panel.text()).toContain("进化后 · 幻聖果心居士");
  await panel.setProps({ number: 116, model: 116, name: "無幻果心居士" });
  expect(panel.text()).toContain("FC2 Wiki · No.116 無幻果心居士");
  expect(panel.text()).not.toContain("资料名称与当前武将不同");
  await panel.setProps({ number: 145, model: 165, name: "第六天魔王・織田信長" });
  expect(panel.text()).toContain("地獄の劫火LV1 [+10]");
  expect(panel.text()).toContain("地獄の却火LV1");
  expect(panel.text()).not.toContain("已略去");
  await panel.setProps({ number: 546, model: 590, name: "源次綱＋" });
  expect(panel.text()).toContain("No.546 源次綱＋");
  expect(panel.text()).not.toContain("前田“槍の又左”利家");
  await panel.setProps({ number: 904, model: 1032, name: "狂信者・大友宗麟" });
  expect(panel.get("article").text()).toContain("截图 No.904");
  expect(panel.get("article").text()).toContain("狂信者・大友宗麟");
  expect(panel.text()).toContain("FC2 原记 No.908，编号以游戏截图为准");
  expect(panel.text()).not.toContain("すまきふなっしー");
  await panel.setProps({ number: 908, model: 5029, name: "すまきふなっしー" });
  expect(panel.text()).toContain("FC2 Wiki · 原表旧号 すまきふなっしー");
  expect(panel.text()).toContain("FC2 原记 No.904");
  expect(panel.text()).not.toContain("狂信者・大友宗麟");
  await panel.setProps({ number: 1395, model: 1616, name: "武振彦命・伊達政宗" });
  expect(panel.text()).toContain("母・お市");
  expect(panel.text()).toContain("同号异名或版本冲突");
  await panel.setProps({ number: 740, model: 789, name: "銀たぬき" });
  expect(panel.text()).toContain("适用于 5 星及以下");
  expect(panel.text()).toContain("星级推定");
  expect(panel.text()).not.toContain("4007");
});

it("shows the selected Wiki name and lets the editor switch to the other spelling", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({ ...tabbedState(), id: 116, collection_no: 116, model_id: 116, name: "幻聖果心居士" }));
  admin.queue.stage = vi.fn();
  const panel = mountAttached(CharacterEditor, { props: { id: 116 }, global: { provide: { admin } } });
  await flushPromises();
  const choices = panel.get('[aria-label="图鉴候选名称"]').findAll("button");
  expect(choices.map(option => option.text())).toEqual(["無幻果心居士", "幻聖果心居士"]);
  expect(admin.queue.stage).not.toHaveBeenCalled();
  expect(panel.get('input[maxlength="100"]').element.value).toBe("幻聖果心居士");
  await choices[0].trigger("click");
  expect(panel.get('input[maxlength="100"]').element.value).toBe("無幻果心居士");
  expect(admin.queue.stage).toHaveBeenCalledTimes(1);
});

it("paginates only unresolved records and resets the page limit after searching", async () => {
  const panel = mountAttached(CharacterResearch, { props: { collectionNo: 1 } });
  const [numbered, unnumbered] = panel.get("summary").text().match(/\d+/g).map(Number);
  expect(panel.findAll("article")).toHaveLength(0);
  panel.element.open = true;
  await panel.trigger("toggle");
  expect(panel.findAll("article")).toHaveLength(30);
  expect(panel.get("button").text()).toBe(`查看更多（剩余 ${numbered + unnumbered - 30} 条）`);
  await panel.get("button").trigger("click");
  expect(panel.findAll("article")).toHaveLength(60);
  await panel.get("input").setValue("嵐の神酒");
  expect(panel.text()).toContain("No.1706 お月見風魔小太郎");
  for (const term of ["幻聖果心居士", "無幻果心居士", "織田氏家紋", "Ｎｏ．００４"]) {
    await panel.get("input").setValue(term);
    expect(panel.findAll("article")).toHaveLength(0);
  }
  await panel.get("input").setValue("");
  expect(panel.findAll("article")).toHaveLength(30);
  panel.element.open = false;
  await panel.trigger("toggle");
  expect(panel.findAll("article")).toHaveLength(0);
});
