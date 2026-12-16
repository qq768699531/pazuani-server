import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import CharacterEditor from "../src/components/CharacterEditor.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("copies a saved character only on explicit confirmation", async () => {
  vi.useFakeTimers();
  const source = {id: 1, name: "Original", model_id: 1, rarity: 1, star_level: 1,
    revision: "r", copy_revision: "copy", attribute: 0, collection_no: 1, collection_visible: true,
    stars: [{rarity_id: 1, star_level: 1}], skill_ids: {em_cnat: 2, em_cnat2: 2, em_cnat3: 2, em_cnat4: 2},
    skill_choices: [], special_types: [], special: {em_geo: 0, em_spatname: "Special",
      em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0}};
  const writes = [];
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (options) writes.push(JSON.parse(options.body));
    return {ok: true, json: async () => options ? {} : structuredClone(source)};
  }));
  const wrapper = mount(CharacterEditor, {props: {id: 1}, global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  const copy = wrapper.findAll("fieldset").find(field => field.find("legend").text() === "复制武将定义");
  await copy.findAll("input")[0].setValue("99");
  await copy.findAll("input")[1].setValue("100");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  await copy.find("button").trigger("click");
  await flushPromises();
  expect(writes[0]).toEqual({id: 99, source_id: 1, collection_no: 100, expected: "copy"});
  expect(wrapper.emitted("created")[0]).toEqual([99]);
  wrapper.unmount();
});

it("requires confirmation to delete and surfaces server refusal", async () => {
  const source = {id: 1, name: "Original", model_id: 1, rarity: 1, star_level: 1,
    revision: "r", copy_revision: "copy", attribute: 0, collection_no: 1, collection_visible: true,
    stars: [], skill_ids: {em_cnat: 2, em_cnat2: 2, em_cnat3: 2, em_cnat4: 2},
    skill_choices: [], special_types: [], special: {em_geo: 0, em_spatname: "Special",
      em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0}};
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => options
    ? {ok: false, json: async () => ({error: "player data exists"})}
    : {ok: true, json: async () => structuredClone(source)}));
  const admin = createAdmin(() => {});
  const wrapper = mount(CharacterEditor, {props: {id: 1}, global: {provide: {admin}}});
  await flushPromises();
  await wrapper.findAll("button").find(button => button.text() === "删除武将").trigger("click");
  await flushPromises();
  expect(confirm).toHaveBeenCalledOnce();
  expect(admin.status.value).toContain("player data exists");
  expect(wrapper.emitted("deleted")).toBeUndefined();
  wrapper.unmount();
});
