import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import Characters from "../src/characters/Characters.vue";
import TextAtlas from "../src/shared/TextAtlas.vue";

async function choose(wrapper, label, value) {
  await wrapper.get(`thead [aria-label="筛选${label}"]`).trigger("click");
  await wrapper.get(`thead [aria-label="${label}条件"]`).setValue(value);
  await flushPromises();
}

async function sort(wrapper, label) {
  await wrapper.get(`thead [aria-label="按${label}排序"]`).trigger("click");
  await flushPromises();
}

it("combines zero-valued filters and numeric sorting across local pages, preserving the search on reset", async () => {
  const entries = Array.from({length: 47}, (_, id) => ({id, name: id === 46 ? "other" : "item " + id, group: id % 2}));
  const wrapper = mount(TextAtlas, {props: {entries, fields: {id: {label: "ID"}, name: {label: "名称"}, group: {label: "分类", choices: ["甲", "乙"]}}},
    global: {provide: {admin: createAdmin()}}});
  await wrapper.get('input[type="search"]').setValue("item");
  await choose(wrapper, "分类", "0");
  await sort(wrapper, "ID");
  expect(wrapper.get("th").attributes("aria-sort")).toBe("ascending");
  await sort(wrapper, "ID");
  expect(wrapper.get("th").attributes("aria-sort")).toBe("descending");
  expect(wrapper.get(".atlas-entry button").text()).toBe("item 44");
  expect(wrapper.findAll(".atlas-entry")).toHaveLength(20);
  await wrapper.get("thead .column-reset").trigger("click");
  expect(wrapper.get(".atlas-entry button").text()).toBe("item 0");
  expect(wrapper.get('input[type="search"]').element.value).toBe("item");
  wrapper.unmount();
});

it("sends combined character options on subsequent pages", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({characters: [{id: 1, name: "a", attribute: 0}], total: 2, page_size: 1}));
  const wrapper = mount(Characters, {global: {provide: {admin}}});
  await flushPromises();
  await sort(wrapper, "图鉴号");
  await sort(wrapper, "图鉴号");
  await choose(wrapper, "属性", "0");
  await choose(wrapper, "星级", "5");
  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  const url = new URL(admin.request.mock.calls.at(-1)[0], "http://localhost");
  expect(Object.fromEntries(url.searchParams)).toMatchObject({
    page: "2", sort: "collection_no", desc: "1", attribute: "0", star_level: "5",
  });
  wrapper.unmount();
});

it("keeps numeric filters accessible in an empty table and cycles back to default order", async () => {
  const fields = {id: {label: "ID"}, name: {label: "名称"}, icon: {label: "图标", number: true}};
  const entries = [{id: 2, name: "B", icon: 0}, {id: 1, name: "A", icon: 1}];
  const wrapper = mount(TextAtlas, {props: {entries, fields}, global: {provide: {admin: createAdmin()}}});
  await choose(wrapper, "图标", "8");
  expect(wrapper.findAll("tbody tr")).toHaveLength(0);
  await wrapper.get("thead input").setValue("");
  expect(wrapper.findAll("tbody tr")).toHaveLength(2);
  await sort(wrapper, "ID");
  expect(wrapper.get("tbody button").text()).toBe("A");
  await sort(wrapper, "ID");
  await sort(wrapper, "ID");
  expect(wrapper.find("[aria-sort]").exists()).toBe(false);
  expect(wrapper.get("tbody button").text()).toBe("B");
  wrapper.unmount();
});
