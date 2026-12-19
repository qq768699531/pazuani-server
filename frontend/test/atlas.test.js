import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Atlas from "../src/characters/Atlas.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => vi.unstubAllGlobals());

it("opens portrait-only models without requesting an avatar or granting a character", async () => {
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({revision: "a", total: 1, page_size: 12,
    items: [{id: 100138, images: ["portrait"], pending: true, characters: [{id: 62, name: "旧定义"}], links: []}]});
  admin.post = vi.fn();
  const wrapper = mount(Atlas, {props: {kind: "models"}, global: {provide: {admin}}});
  await flushPromises();
  await wrapper.get("select").setValue("pending");
  await flushPromises();
  expect(admin.request.mock.calls.at(-1)[0]).toContain("filter=pending");
  expect(wrapper.text()).toContain("仅立绘");
  expect(wrapper.findAll("img").every(img => img.attributes("src").endsWith("100138/portrait"))).toBe(true);
  expect(wrapper.text()).not.toContain("新增妖魔");
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});

it("keeps separate raid art, protects drafts and reports concurrent edits", async () => {
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({revision: "r", total: 0, page_size: 12, items: []});
  admin.post = vi.fn().mockRejectedValueOnce(new Error("配置已变化")).mockResolvedValue({revision: "next"});
  const wrapper = mount(Atlas, {props: {kind: "monsters"},
    global: {provide: {admin}}});
  await flushPromises();
  await wrapper.findAll("button").find(button => button.text() === "新增妖魔").trigger("click");
  const form = wrapper.get('[aria-label="妖魔详情"] form');
  expect(wrapper.get(".atlas-actions").findAll("button").map(b => b.text())).toEqual(["保存", "新增妖魔", "删除妖魔"]);
  expect(wrapper.get(".atlas-actions [form]").attributes("form")).toBe(form.attributes("id"));
  expect(wrapper.text()).not.toContain("按编号轮换");
  await form.get("input[maxlength]").setValue("影");
  const fields = form.findAll('input[type="number"]').slice(0, 4);
  expect(fields.map(field => field.element.value)).toEqual(["", "", "", ""]);
  await fields[0].setValue("90");
  await fields[1].setValue("100132");
  await fields[2].setValue("100138");
  await fields[3].setValue("62");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await form.trigger("submit");
  await flushPromises();
  expect(wrapper.text()).toContain("配置已变化");
  expect(form.get("input[maxlength]").element.value).toBe("影");
  expect(admin.post).toHaveBeenCalledWith("/admin/api/atlas", {operation: "create", expected: "r",
    item: expect.objectContaining({id: 90, template_id: 62, name: "影", model_id: 100132, battle_model_id: 100138, enabled: false})});
  await form.trigger("submit");
  await flushPromises();
  expect(admin.unsavedPrompt.value).toBe("");
  wrapper.unmount();
});

it("jumps pages and opens linked records by definition ID instead of model ID", async () => {
  const admin = createAdmin();
  const row = {id: 500, images: ["portrait", "avatar"], characters: [
    {id: 30, name: "武将", playable: true}, {id: 31, name: "旧记录", playable: false, archived: true}],
    links: [{kind: "monsters", id: 90, name: "妖魔", usage: "战斗模型"}]};
  admin.request = vi.fn(async path => ({revision: "v", total: 13, page_size: 12,
    page: path.endsWith("page=2") ? 2 : 1, items: [row]}));
  const wrapper = mount(Atlas, {props: {kind: "models"}, global: {provide: {admin}}});
  await flushPromises();
  await wrapper.get("#models-page-input").setValue("2");
  await wrapper.get(".page-jump").trigger("submit");
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 2 页");
  const links = wrapper.get('[aria-label="关联记录"]').findAll("button");
  expect(links).toHaveLength(3);
  expect(links[2].element.disabled).toBe(true);
  admin.post = vi.fn();
  for (const button of links) await button.trigger("click");
  expect(wrapper.emitted("open")).toEqual([["monsters", 90], ["characters", 30]]);
  expect(wrapper.text()).not.toMatch(/转入妖魔图鉴|设为仅资源|恢复为武将/);
  expect(wrapper.find(".atlas-actions").exists()).toBe(false);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});
