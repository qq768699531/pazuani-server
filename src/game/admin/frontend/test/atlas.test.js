import { applyFilters } from "./filters.js";
import { expect, it, vi } from "vitest";
import { flushPromises, mount, shallowMount } from "@vue/test-utils";
import App from "../src/App.vue";
import Atlas from "../src/characters/Atlas.vue";
import { createAdmin } from "../src/context.js";

it("links the model library to the character atlas", async () => {
  const app = shallowMount(App);
  const nav = app.get("main > nav");
  expect(nav.text()).toContain("武将图鉴");
  expect(nav.text()).not.toContain("妖魔图鉴");
  await nav.findAll("button").find(button => button.text() === "模型资源库").trigger("click");
  await flushPromises();
  app.getComponent(Atlas).vm.$emit("open", "characters", 36);
  await flushPromises();
  expect(app.getComponent({name: "Characters"}).props("focus")).toBe(36);
  app.unmount();
});

it("opens portrait-only models without requesting an avatar or granting a character", async () => {
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({total: 1, page_size: 12,
    items: [{id: 100138, images: ["portrait"], pending: true, characters: [{id: 62, name: "缺图武将", playable: false}], links: []}]});
  admin.post = vi.fn();
  const wrapper = mount(Atlas, {global: {provide: {admin}}});
  await flushPromises();
  await applyFilters(wrapper, {filter: "pending"});
  await flushPromises();
  expect(admin.request.mock.calls.at(-1)[0]).toContain("filter=pending");
  expect(wrapper.text()).toContain("仅立绘");
  expect(wrapper.findAll("img").every(img => img.attributes("src").endsWith("100138/portrait"))).toBe(true);
  expect(wrapper.find("option[value=archived]").exists()).toBe(false);
  expect(wrapper.get('[aria-label="关联记录"] button').element.disabled).toBe(true);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});

it("labels only the avatars made from the same model's portrait and preserves focus", async () => {
  const admin = createAdmin();
  const items = [100137, 100138].map(id => ({
    id, images: ["avatar", "portrait"], generated_avatar: id === 100138,
    characters: [{id: 62, name: "武将", playable: true}], links: [],
  }));
  admin.request = vi.fn().mockResolvedValue({total: 14, page_size: 12, page: 2, items});
  const wrapper = mount(Atlas, {props: {focus: 100138}, global: {provide: {admin}}});
  await flushPromises();
  expect(admin.request.mock.calls[0][0]).toContain("kind=models");
  expect(admin.request.mock.calls[0][0]).toContain("focus=100138");
  expect(wrapper.get('.atlas-entry.table-primary').text()).toContain("补制头像");
  const detail = wrapper.get('[aria-label="模型详情"]');
  expect(detail.get('img[alt="头像"]').attributes("src")).toMatch(/100138\/avatar$/);
  expect(detail.text()).toContain("同模型立绘补制");
  expect(detail.text()).toContain("非原始头像");
  await wrapper.get(".atlas-entry").trigger("click");
  await flushPromises();
  expect(detail.get('img[alt="头像"]').attributes("src")).toMatch(/100137\/avatar$/);
  expect(detail.text()).not.toContain("补制");
  admin.request.mockResolvedValueOnce({total: 1, page_size: 12, page: 1, items: [items[1]]});
  await applyFilters(wrapper, {filter: "generated"});
  await flushPromises();
  expect(admin.request.mock.calls.at(-1)[0]).toContain("filter=generated&page=1");
  expect(wrapper.findAll(".atlas-entry")).toHaveLength(1);
  expect(detail.text()).toContain("同模型立绘补制");
  wrapper.unmount();
});

it("jumps pages and opens linked records by definition ID instead of model ID", async () => {
  const admin = createAdmin();
  const row = {id: 500, images: ["portrait", "avatar"], characters: [
    {id: 30, name: "武将", playable: true}],
    links: [{kind: "characters", id: 90, name: "武将甲", usage: "觉醒模型", playable: true},
      {kind: "characters", id: 91, name: "武将乙", usage: "换装模型", playable: true}]};
  admin.request = vi.fn(async path => ({total: 13, page_size: 12,
    page: path.endsWith("page=2") ? 2 : 1, items: [row]}));
  const wrapper = mount(Atlas, {global: {provide: {admin}}});
  await flushPromises();
  await wrapper.get("#models-page-input").setValue("2");
  await wrapper.get(".page-jump").trigger("submit");
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 2 页");
  const links = wrapper.get('[aria-label="关联记录"]').findAll("button");
  expect(links).toHaveLength(3);
  expect(links.map(button => button.get(".resource-id").text())).toEqual(["武将 #90", "武将 #91", "武将 #30"]);
  expect(links.map(button => button.get(".resource-name").text())).toEqual(["武将甲", "武将乙", "武将"]);
  expect(links.map(button => button.get(".resource-note").text())).toEqual(["觉醒模型", "换装模型", "基础模型"]);
  admin.post = vi.fn();
  for (const button of links) await button.trigger("click");
  expect(wrapper.emitted("open")).toEqual([["characters", 90], ["characters", 91], ["characters", 30]]);
  expect(wrapper.find(".atlas-actions").exists()).toBe(false);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});
