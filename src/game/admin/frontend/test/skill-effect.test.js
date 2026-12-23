import "./filters.js";
import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import SkillEffect from "../src/skills/SkillEffect.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); });

it("previews a zero-based icon before staging its one-based network value", async () => {
  vi.useFakeTimers();
  const effect = {id: 42, kind: "special", values: {em_geo: "1", em_spaticonid: "7"},
    revision: "old", references: [2]};
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({items: [{id: 20, selectable: true, images: []}], total: 1});
  admin.post = vi.fn().mockRejectedValue(new Error("conflict"));
  const wrapper = mount(SkillEffect, {props: {effect}, global: {provide: {admin}}});
  await wrapper.get("button").trigger("click");
  await flushPromises();
  await wrapper.get("[aria-pressed]").trigger("click");
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/special-types/19/icon?attribute=0");
  expect(admin.queue.pending()).toBe(false);
  await wrapper.findAll("button").at(-1).trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenCalledWith("/admin/api/special-effect", {
    id: 42, kind: "special", changes: {em_geo: "20"}, expected: "old",
  });
  expect(admin.queue.pending()).toBe(true);
  wrapper.unmount();
});

it("retains failures and retries only changed protocol fields", async () => {
  vi.useFakeTimers();
  const effect = {id: 42, kind: "skill", values: {em_cnat_red: "1.0", em_cnat_blue: "2.0"},
    revision: "old", references: [2, 3]};
  const admin = createAdmin();
  admin.post = vi.fn().mockRejectedValueOnce(new Error("conflict"))
    .mockResolvedValueOnce({values: {...effect.values, em_cnat_red: "3.5"}, revision: "next", skill_revisions: {}});
  const wrapper = mount(SkillEffect, {props: {effect}, global: {provide: {admin}}});
  expect(wrapper.find("fieldset fieldset").exists()).toBe(false);
  expect(wrapper.text()).toContain("使用此记录的武将");
  await wrapper.find("input").setValue("3.5");
  await vi.advanceTimersByTimeAsync(5000);
  expect(wrapper.find("input").element.value).toBe("3.5");
  expect(admin.queue.pending()).toBe(true);
  expect(admin.status.value).toContain("conflict");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/skill-effect", {
    id: 42, kind: "skill", changes: {em_cnat_red: "3.5"}, expected: "old",
  });
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});

it("uses the returned revision when edited during a save", async () => {
  vi.useFakeTimers();
  const effect = {id: 42, kind: "skill", values: {em_cnat_red: "1.0"},
    revision: "old", references: [2]};
  const admin = createAdmin();
  let release;
  admin.post = vi.fn().mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockResolvedValueOnce({values: {em_cnat_red: "3.0"}, revision: "last", skill_revisions: {}});
  const wrapper = mount(SkillEffect, {props: {effect}, global: {provide: {admin}}});
  await wrapper.find("input").setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  await wrapper.find("input").setValue("3");
  release({values: {em_cnat_red: "2.0"}, revision: "next", skill_revisions: {}});
  await flushPromises();
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/skill-effect", {
    id: 42, kind: "skill", changes: {em_cnat_red: "3"}, expected: "next",
  });
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});

it("uses only the icon to show the special pattern", () => {
  const effect = {id: 1, kind: "special", values: {em_geo: "1"}, references: []};
  const rules = [{name: "兜割", shape: ["#."], rate: 1}];
  const wrapper = mount(SkillEffect, {props: {effect, rules}, global: {provide: {admin: createAdmin()}}});
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/special-types/0/icon?attribute=0");
  expect(wrapper.text()).not.toMatch(/■|□/);
  wrapper.unmount();
});
