import { applyFilters } from "./filters.js";
import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import Items from "../src/items/Items.vue";
import Friends from "../src/friends/Friends.vue";

it("guards unsaved edits and uses the saved revision for the next item change", async () => {
  const admin = createAdmin(() => {});
  admin.request = async () => ({items: [{item_id: 0, revision: "v0",
    values: {use_item_id: 0, name: "Old", txt: "", ctgry_id: 0, icon_id: 0}}]});
  admin.post = vi.fn(async (_, body) => ({...body, revision: "v1"}));
  const view = mount(Items, {global: {provide: {admin}}});
  await flushPromises();
  expect(view.text()).not.toContain("重新读取");
  expect(view.get(".list-panel h2").text()).toBe("道具图鉴");
  expect(view.get(".atlas-actions").findAll("button").map(b => b.text())).toEqual(["保存"]);
  expect(view.find("#item-form").exists()).toBe(false);
  await view.get(".atlas-list tbody button").trigger("click");
  expect(view.findAll("#item-form input:disabled").map(field => field.element.value)).toEqual(["0", "0"]);
  expect(view.findAll("#item-form input[type=number]")).toHaveLength(2);
  await view.get('#item-form input:not([disabled]):not([type])').setValue("Potion");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await view.get("#item-form").trigger("submit");
  await flushPromises();
  expect(admin.post.mock.calls[0][1]).toMatchObject({item_id: 0, expected: "v0"});
  expect(admin.unsavedPrompt.value).toBe("");
  await view.get("textarea").setValue("New");
  await view.get("#item-form").trigger("submit");
  expect(admin.post.mock.calls[1][1]).toMatchObject({values: {txt: "New"}, expected: "v1"});
});

it("pages, searches and clears the item list without discarding a draft", async () => {
  const admin = createAdmin(() => {});
  admin.request = async () => ({items: Array.from({length: 32}, (_, item_id) => ({
    item_id, revision: "v1", values: {name: "药 " + item_id, txt: "", use_item_id: 1, ctgry_id: 0, icon_id: 2},
  }))});
  const wrapper = mount(Items, {global: {provide: {admin}}});
  await flushPromises();
  await wrapper.get(".paging .btn-group button:nth-child(3)").trigger("click");
  await flushPromises();
  expect(wrapper.get(".paging").text()).toContain("第 2 / 2 页");
  await wrapper.get(".atlas-list tbody button").trigger("click");
  await wrapper.get("textarea").setValue("草稿");
  await applyFilters(wrapper, {search: "药 0"});
  expect(wrapper.findAll(".atlas-entry")).toHaveLength(1);
  await applyFilters(wrapper, {search: ""});
  expect(wrapper.get(".paging").text()).toContain("第 1 / 2 页");
  expect(wrapper.get("textarea").element.value).toBe("草稿");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  wrapper.unmount();
});

it("opens the selected player and displays incoming requests read-only", async () => {
  const admin = createAdmin(() => {});
  const state = {incoming: ["two"], outgoing: [], friends: [], capacity: 5, revision: "old"};
  admin.request = vi.fn(async path => path.includes("players?")
    ? {players: [{user_id: "a&b"}], total: 1, page_size: 50} : state);
  admin.post = vi.fn(async () => ({...state, incoming: [], friends: [{user_id: "two", since: 1}]}));
  const view = mount(Friends, {global: {provide: {admin}}});
  await flushPromises();
  await view.get(".atlas-list tbody button").trigger("click");
  await flushPromises();
  expect(view.text()).not.toContain("重新读取");
  expect(admin.request).toHaveBeenLastCalledWith("/admin/api/friends?id=a%26b");
  expect(view.text()).toContain("two");
  expect(view.find("fieldset button").exists()).toBe(false);
});
