import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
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
  const attributeRadios = wrapper.findAll('input[name="batch-attribute"]');
  expect(attributeRadios.map(input => input.attributes("aria-label")))
    .toEqual([undefined, "FLAME", "ICE", "STORM", "HOLY", "MAGIC"]);
  expect(wrapper.findAll(".batch-attribute .attribute-icon img").map(image => image.attributes("src")))
    .toEqual(Array.from({length: 5}, (_, index) => `/admin/api/attribute-icons/${index}`));
  await attributeRadios[4].setValue();
  await wrapper.find('input[type="number"]').setValue("90000");
  await wrapper.findAll("select")[0].setValue("false");
  await checks[3].setValue(true);
  await vi.advanceTimersByTimeAsync(5000);
  expect(changes).toEqual([
    {id: 1, expected: "r1", attribute: 3, collection_no: 90000, collection_visible: false},
    {id: 2, expected: "r2", attribute: 3, collection_no: 90001, collection_visible: false},
  ]);
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});

it("keeps batch edits isolated in its own list tab without losing them while switching tabs", async () => {
  vi.useFakeTimers();
  const characters = [{id: 1, name: "C1", revision: "r1", star_level: 1, star_id: 0,
    attribute: 0, collection_no: 1, collection_visible: true}];
  let payload;
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options) {
      payload = JSON.parse(options.body);
      return {ok: true, json: async () => ({revisions: {"1": "r2"}})};
    }
    return {ok: true, json: async () => path.includes("/stars") ? {stars: []} :
      {characters, total: 1, page_size: 10}};
  }));
  const admin = createAdmin();
  const wrapper = mount(Characters, {global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  const tabs = wrapper.findAll('[role="tab"]');
  const shown = selector => wrapper.find(selector).element.style.display !== "none";
  expect(tabs[0].text()).toContain("武将列表");
  expect(tabs[1].text()).toContain("批量操作");
  expect(shown("#list-panel-list")).toBe(true);
  expect(shown("#list-panel-batch")).toBe(false);

  await wrapper.findAll('input[type="checkbox"]')[0].setValue(true);
  await tabs[1].trigger("click");
  expect(shown("#list-panel-list")).toBe(false);
  expect(shown("#list-panel-batch")).toBe(true);
  await wrapper.find('input[name="batch-attribute"][value="3"]').setValue();
  await wrapper.find('input[type="number"]').setValue("50");

  await tabs[0].trigger("click");
  expect(shown("#list-panel-list")).toBe(true);
  expect(shown("#list-panel-batch")).toBe(false);
  expect(wrapper.find('input[name="batch-attribute"][value="3"]').element.checked).toBe(true);
  expect(wrapper.find('input[type="number"]').element.value).toBe("50");
  expect(admin.queue.pending()).toBe(false);

  await tabs[1].trigger("click");
  await wrapper.findAll('input[type="checkbox"]')[1].setValue(true);
  expect(admin.queue.pending()).toBe(true);
  await tabs[0].trigger("click");
  await tabs[1].trigger("click");
  expect(wrapper.findAll('input[type="checkbox"]')[1].element.checked).toBe(true);
  expect(admin.queue.pending()).toBe(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(payload).toEqual({changes: [{id: 1, expected: "r1", attribute: 3, collection_no: 50}]});
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});
