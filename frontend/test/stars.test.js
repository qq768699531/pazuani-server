import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("creates and deletes a star only after explicit confirmation", async () => {
  vi.useFakeTimers();
  const rows = [{rarity_id: 1, star_level: 1}];
  const writes = [];
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options) {
      writes.push({path, payload: JSON.parse(options.body)});
      if (path.endsWith("star-delete")) rows.pop();
      else rows.push({rarity_id: 99, star_level: 3});
      return {ok: true, json: async () => ({})};
    }
    return {ok: true, json: async () => path.endsWith("/stars") ? {stars: [...rows]} :
      {characters: [], total: 0, page_size: 50}};
  }));
  const admin = createAdmin();
  const wrapper = mount(Characters, {global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  const inputs = wrapper.findAll("fieldset").at(-1).findAll('input[type="number"]');
  await inputs[0].setValue("99");
  await inputs[1].setValue("3");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  await wrapper.findAll("button").find(button => button.text() === "新增星级定义").trigger("click");
  await flushPromises();
  expect(writes[0]).toEqual({path: "/admin/api/stars", payload: {rarity_id: 99, star_level: 3, expected: null}});
  await wrapper.findAll("button").filter(button => button.text() === "删除").at(-1).trigger("click");
  await flushPromises();
  expect(writes[1]).toEqual({path: "/admin/api/star-delete", payload: {rarity_id: 99, expected: 3}});
  expect(confirm).toHaveBeenCalledTimes(2);
  wrapper.unmount();
});
