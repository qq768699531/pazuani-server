import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/components/Characters.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("applies a confirmed batch only to selected character revisions", async () => {
  vi.useFakeTimers();
  const characters = [1, 2, 3].map(id => ({id, name: `C${id}`, revision: `r${id}`, star_level: 1, attribute: 0}));
  let changes;
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options) {
      changes = JSON.parse(options.body).changes;
      return {ok: true, json: async () => ({revisions: {"1": "new1", "2": "new2"}})};
    }
    return {ok: true, json: async () => path.includes("/stars") ? {stars: []} :
      {characters, total: 3, page_size: 50}};
  }));
  const admin = createAdmin();
  const wrapper = mount(Characters, {global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  const checks = wrapper.findAll('input[type="checkbox"]');
  await checks[0].setValue(true);
  await checks[1].setValue(true);
  await wrapper.findAll("select")[0].setValue("3");
  await wrapper.find('input[type="number"]').setValue("90000");
  await wrapper.findAll("select")[1].setValue("false");
  await checks[3].setValue(true);
  await vi.advanceTimersByTimeAsync(5000);
  expect(changes).toEqual([
    {id: 1, expected: "r1", attribute: 3, collection_no: 90000, collection_visible: false},
    {id: 2, expected: "r2", attribute: 3, collection_no: 90001, collection_visible: false},
  ]);
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});
