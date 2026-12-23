import { applyFilters, filterDialog } from "./filters.js";
import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import Characters from "../src/characters/Characters.vue";
import TextAtlas from "../src/shared/TextAtlas.vue";

async function sort(wrapper, label) {
  await wrapper.get(`thead [aria-label="按${label}排序"]`).trigger("click");
  await flushPromises();
}

it("combines zero-valued filters and numeric sorting across local pages, clearing all conditions on reset", async () => {
  const entries = Array.from({length: 47}, (_, id) => ({id, name: id === 46 ? "other" : "item " + id, group: id % 2}));
  const wrapper = mount(TextAtlas, {props: {entries, fields: {id: {label: "ID"}, name: {label: "名称"}, group: {label: "分类", choices: ["甲", "乙"]}}},
    global: {provide: {admin: createAdmin()}}});
  expect(wrapper.find('[role="search"]').exists()).toBe(false);
  await applyFilters(wrapper, {search: "item", group: "0"});
  expect(wrapper.find("thead select").exists()).toBe(false);
  const dialog = await filterDialog(wrapper);
  expect(dialog.get("input").element.value).toBe("item");
  await dialog.get("input").setValue("other");
  await dialog.get(".btn-close").trigger("click");
  await sort(wrapper, "ID");
  expect(wrapper.get("th").attributes("aria-sort")).toBe("ascending");
  await sort(wrapper, "ID");
  expect(wrapper.get("th").attributes("aria-sort")).toBe("descending");
  expect(wrapper.get(".atlas-entry button").text()).toBe("item 44");
  expect(wrapper.findAll(".atlas-entry")).toHaveLength(20);
  const reset = await filterDialog(wrapper);
  await reset.get(".btn-link").trigger("click");
  expect(wrapper.get(".atlas-entry button").text()).toBe("item 0");
  expect(wrapper.get('header [aria-label="筛选"]').classes()).toContain("btn-outline-secondary");
  expect(wrapper.find("[aria-sort]").exists()).toBe(false);
  wrapper.unmount();
});

it("sends combined character options on subsequent pages", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({characters: [{id: 1, name: "a", attribute: 0}], total: 2, page_size: 1}));
  const wrapper = mount(Characters, {global: {provide: {admin}}});
  await flushPromises();
  await sort(wrapper, "图鉴号");
  await sort(wrapper, "图鉴号");
  expect(wrapper.findAll('header [aria-haspopup="dialog"]')).toHaveLength(1);
  expect(wrapper.find('thead [aria-haspopup="dialog"]').exists()).toBe(false);
  const trigger = wrapper.get('header [aria-label="筛选"]');
  expect(trigger.classes()).toContain("btn-outline-secondary");
  expect(trigger.find("svg").exists()).toBe(true);
  expect(trigger.text()).toBe("");
  const invalid = await filterDialog(wrapper);
  await invalid.get('[name="id_min"]').setValue("20");
  await invalid.get('[name="id_max"]').setValue("10");
  await invalid.get("form").trigger("submit");
  expect(invalid.get('[role="alert"]').text()).toContain("最小值不能大于最大值");
  expect(admin.request).toHaveBeenCalledTimes(3);
  await invalid.get(".btn-close").trigger("click");
  const ranges = {id_min: "0", id_max: "100", collection_no_min: "38", collection_no_max: "50"};
  await applyFilters(wrapper, {...ranges, attribute: "0", star_level: "5"});
  expect(trigger.text()).toBe("");
  expect(trigger.classes()).toContain("btn-primary");
  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  const url = new URL(admin.request.mock.calls.at(-1)[0], "http://localhost");
  expect(Object.fromEntries(url.searchParams)).toMatchObject({
    ...ranges, page: "2", sort: "collection_no", desc: "1", attribute: "0", star_level: "5",
  });
  wrapper.unmount();
});

it("keeps numeric filters accessible in an empty table and cycles back to default order", async () => {
  const fields = {id: {label: "ID"}, name: {label: "名称"}, icon: {label: "图标", number: true}};
  const entries = [{id: 2, name: "B", icon: 0}, {id: 1, name: "A", icon: 1}];
  const wrapper = mount(TextAtlas, {props: {entries, fields}, global: {provide: {admin: createAdmin()}}});
  await applyFilters(wrapper, {icon_max: "0"});
  expect(wrapper.findAll("tbody tr")).toHaveLength(1);
  expect(wrapper.get("tbody button").text()).toBe("B");
  await applyFilters(wrapper, {icon_min: "8", icon_max: ""});
  expect(wrapper.findAll("tbody tr")).toHaveLength(0);
  await applyFilters(wrapper, {icon_min: ""});
  expect(wrapper.findAll("tbody tr")).toHaveLength(2);
  await sort(wrapper, "ID");
  expect(wrapper.get("tbody button").text()).toBe("A");
  await sort(wrapper, "ID");
  await sort(wrapper, "ID");
  expect(wrapper.find("[aria-sort]").exists()).toBe(false);
  expect(wrapper.get("tbody button").text()).toBe("B");
  wrapper.unmount();
});
