import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
import TextAtlas from "../src/shared/TextAtlas.vue";
import AtlasOptions from "../src/shared/AtlasOptions.vue";
import { createAdmin } from "../src/context.js";

async function choose(wrapper, values) {
  const panel = wrapper.getComponent(AtlasOptions);
  await panel.get("button[aria-expanded]").trigger("click");
  for (const [label, value] of Object.entries(values)) {
    await panel.get(`[aria-label="${label}"]`).setValue(value);
  }
  await panel.get("form").trigger("submit");
  await flushPromises();
}

it("combines zero-valued filters and numeric sorting across local pages, preserving the search on reset", async () => {
  const entries = Array.from({length: 47}, (_, id) => ({id, name: id === 46 ? "other" : "item " + id, group: id % 2}));
  const wrapper = mount(TextAtlas, {props: {entries, fields: {id: {label: "ID"}, group: {label: "分类", choices: ["甲", "乙"]}}},
    global: {provide: {admin: createAdmin()}}});
  await wrapper.get('input[type="search"]').setValue("item");
  await choose(wrapper, {排序依据: "id", 顺序: "1", 筛选分类: "0"});
  expect(wrapper.get(".atlas-entry").text()).toBe("item 44");
  expect(wrapper.findAll(".atlas-entry")).toHaveLength(20);
  await wrapper.getComponent(AtlasOptions).get(".btn-link").trigger("click");
  expect(wrapper.get(".atlas-entry").text()).toBe("item 0");
  expect(wrapper.get('input[type="search"]').element.value).toBe("item");
  wrapper.unmount();
});

it("sends combined character options on subsequent pages", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({characters: [{id: 1, name: "a", attribute: 0}], total: 2, page_size: 1}));
  const wrapper = mount(Characters, {global: {provide: {admin}}});
  await flushPromises();
  await choose(wrapper, {排序依据: "collection_no", 顺序: "1", 筛选属性: "0", 筛选星级: "5"});
  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  const url = new URL(admin.request.mock.calls.at(-1)[0], "http://localhost");
  expect(Object.fromEntries(url.searchParams)).toMatchObject({
    page: "2", sort: "collection_no", desc: "1", attribute: "0", star_level: "5",
  });
  wrapper.unmount();
});
