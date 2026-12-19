import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("requires confirmation to delete and surfaces server refusal", async () => {
  const source = {id: 1, name: "Original", model_id: 1, star_id: 1, star_level: 1,
    revision: "r", copy_revision: "copy", attribute: 0, collection_no: 1,
    stars: [], skill_ids: {em_cnat: 2, em_cnat2: 2, em_cnat3: 2, em_cnat4: 2},
    skill_choices: [], special_types: [], special: {em_geo: 0, em_spatname: "Special",
      em_spattribute: 0, em_spaticonid: 0, em_spateffectid: 0}};
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  const admin = createAdmin(() => {});
  admin.request = vi.fn(async path => path.includes("?")
    ? {characters: [source], total: 1, page: 1, page_size: 10} : structuredClone(source));
  admin.post = vi.fn().mockRejectedValue(new Error("player data exists"));
  const wrapper = mount(Characters, {global: {provide: {admin}}});
  await flushPromises();
  const actions = wrapper.get(".atlas-actions");
  expect(actions.findAll("button").map(button => button.text())).toEqual(["保存", "新增武将", "删除武将"]);
  const remove = actions.get(".btn-outline-danger");
  expect(remove.element.disabled).toBe(true);
  await wrapper.get(".atlas-choice").trigger("click");
  await flushPromises();
  expect(remove.element.disabled).toBe(false);
  await remove.trigger("click");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/character-delete", {id: 1, expected: "copy"});
  expect(confirm).toHaveBeenCalledOnce();
  expect(admin.status.value).toContain("player data exists");
  expect(wrapper.get(".character-identity h2").text()).toBe("Original");
  wrapper.unmount();
});
