import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import CharacterEditor from "../src/characters/CharacterEditor.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("requires confirmation to delete and surfaces server refusal", async () => {
  const source = {id: 1, name: "Original", model_id: 1, star_id: 1, star_level: 1,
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
