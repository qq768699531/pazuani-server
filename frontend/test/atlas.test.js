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
  await wrapper.get('[aria-label="模型详情"] button').trigger("click");
  expect(wrapper.emitted("create")[0]).toEqual([{id: 100138, template: 62}]);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});

it("keeps separate raid art, protects drafts and reports concurrent edits", async () => {
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({revision: "r", total: 0, page_size: 12, items: []});
  admin.post = vi.fn().mockRejectedValueOnce(new Error("配置已变化")).mockResolvedValue({revision: "next"});
  const wrapper = mount(Atlas, {props: {kind: "monsters", seed: {id: 100138, template: 62}},
    global: {provide: {admin}}});
  await flushPromises();
  const form = wrapper.get('[aria-label="妖魔详情"] form');
  await form.get("input[maxlength]").setValue("影");
  await form.findAll('input[type="number"]')[1].setValue("100132");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await form.trigger("submit");
  await flushPromises();
  expect(wrapper.text()).toContain("配置已变化");
  expect(form.get("input[maxlength]").element.value).toBe("影");
  expect(admin.post).toHaveBeenCalledWith("/admin/api/atlas", {operation: "create", expected: "r",
    item: expect.objectContaining({name: "影", model_id: 100132, battle_model_id: 100138, enabled: false})});
  await form.trigger("submit");
  await flushPromises();
  expect(admin.unsavedPrompt.value).toBe("");
  wrapper.unmount();
});
