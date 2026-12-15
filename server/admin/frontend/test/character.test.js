import { afterEach, expect, it, vi } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import CharacterEditor from "../src/components/CharacterEditor.vue";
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
