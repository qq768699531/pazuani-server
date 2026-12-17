import { afterEach, expect, it, vi } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import CharacterEditor from "../src/characters/CharacterEditor.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => vi.useRealTimers());

it("saves all twenty special types and other edited fields, then reloads them", async () => {
  vi.useFakeTimers();
  const state = {
    id: 1, model_id: 1, name: "Original", rarity: 1, star_level: 1, revision: "r0",
    attribute: 0, collection_no: 1, collection_visible: true,
    stars: [{rarity_id: 1, star_level: 1}, {rarity_id: 2, star_level: 2}],
    skill_ids: {em_cnat: 2000, em_cnat2: 2000, em_cnat3: 2000, em_cnat4: 2000},
    skill_choices: [{id: 2000, name: "A", type_index: 55, selectable: true},
      {id: 2001, name: "B", type_index: 56, selectable: true}],
    special_types: Array.from({length: 20}, (_, i) => i),
    special: {em_geo: 100, em_spatname: "Local", em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0},
  };
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (!options) return {ok: true, json: async () => structuredClone(state)};
    const change = JSON.parse(options.body).changes[0];
    writes.push(change);
    if (change.expected !== state.revision) return {ok: false, json: async () => ({error: "conflict"})};
    for (const key of ["name", "attribute", "rarity", "collection_no", "collection_visible"]) if (key in change) state[key] = change[key];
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
  await wrapper.find('input[maxlength="100"]').setValue("Edited");
  await wrapper.findAll('input[type="number"]')[0].setValue("90000");
  await wrapper.find('input[type="checkbox"]').setValue(false);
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
  expect(state.name).toBe("Edited");
  expect(state.collection_no).toBe(90000);
  expect(state.collection_visible).toBe(false);
  wrapper.unmount();
  const reopened = mountEditor();
  await flushPromises();
  expect(reopened.find('input[maxlength="100"]').element.value).toBe("Edited");
  expect(reopened.find('input[name="special"][value="20"]').element.checked).toBe(true);
  expect(reopened.findAll('input[type="number"]')[0].element.value).toBe("90000");
  expect(reopened.find('input[type="checkbox"]').element.checked).toBe(false);
  reopened.unmount();
  vi.unstubAllGlobals();
});

it("groups detail editing into tabs and keeps unsaved form and nested child edits across tab switches", async () => {
  vi.useFakeTimers();
  const state = {
    id: 1, model_id: 1, name: "Original", rarity: 1, star_level: 1, revision: "r0",
    attribute: 0, collection_no: 1, collection_visible: true,
    stars: [{rarity_id: 1, star_level: 1}],
    skill_ids: {em_cnat: 2000, em_cnat2: 2000, em_cnat3: 2000, em_cnat4: 2000},
    skill_choices: [{id: 2000, name: "A", type_index: 55, selectable: true}],
    special_types: [0, 1],
    special: {em_geo: 1, em_spatname: "Special", em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0},
    statistics: {em_hpmini: "1", em_hpmax: "2", em_atmini: "3", em_atmax: "4",
      em_remini: "5", em_remax: "6", em_hprate: "1.0", em_atrate: "1.0",
      em_rerate: "1.0", em_defrate: "1.0", em_maxlv: "10"},
    statistics_revision: "s0",
    initial_values: {model_id: "1", hp_up: "0", atk_up: "0", rec_up: "0", lv: "0", cost: "0"},
    initial_revision: "i0", awake_model_id: 0, copy_revision: "copy",
  };
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (!options) return {ok: true, json: async () => structuredClone(state)};
    const body = JSON.parse(options.body);
    writes.push({path, body});
    if (path.endsWith("character-statistics")) {
      state.statistics = {...state.statistics, ...body.changes};
      state.statistics_revision = "s1";
      return {ok: true, json: async () => ({values: state.statistics, revision: "s1"})};
    }
    state.revision = "r1";
    return {ok: true, json: async () => ({revisions: {"1": "r1"}})};
  }));
  const wrapper = mount(CharacterEditor, {props: {id: 1}, global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  const tabs = wrapper.findAll('.detail-tabs [role="tab"]');
  const shown = selector => wrapper.find(selector).element.style.display !== "none";
  expect(tabs.map(tab => tab.text())).toEqual(["基础信息", "必杀与加护", "成长数值", "模型与觉醒", "复制与删除"]);
  expect(shown("#detail-panel-basic")).toBe(true);
  expect(shown("#detail-panel-special")).toBe(false);
  expect(wrapper.find('img[alt="角色大立绘"]').attributes("src")).toBe("/admin/api/characters/1/portrait");
  expect(wrapper.find('#avatar img').attributes("src")).toBe("/admin/api/characters/1/avatar");
  expect(wrapper.find('#special-icon img').attributes("src")).toBe("/admin/api/special-types/0/icon?attribute=0");

  await wrapper.find('input[maxlength="100"]').setValue("Draft");
  await tabs[2].trigger("click");
  expect(shown("#detail-panel-growth")).toBe(true);
  expect(shown("#detail-panel-basic")).toBe(false);
  await wrapper.find("#detail-panel-growth input").setValue("9");
  await tabs[1].trigger("click");
  expect(shown("#detail-panel-special")).toBe(true);
  await wrapper.find("#detail-panel-special input").setValue();
  await tabs[0].trigger("click");
  expect(shown("#detail-panel-basic")).toBe(true);
  expect(wrapper.find('input[maxlength="100"]').element.value).toBe("Draft");
  await tabs[2].trigger("click");
  expect(wrapper.find("#detail-panel-growth input").element.value).toBe("9");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes.find(write => write.path.endsWith("/characters")).body).toEqual({
    changes: [{id: 1, expected: "r0", name: "Draft"}],
  });
  expect(writes.find(write => write.path.endsWith("character-statistics")).body).toEqual({
    id: 1, changes: {em_hpmini: "9"}, expected: "s0",
  });
  wrapper.unmount();
});
