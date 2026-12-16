import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import SkillEffect from "../src/components/SkillEffect.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); });

it("retains failures and retries only changed protocol fields", async () => {
  vi.useFakeTimers();
  const effect = {id: 42, kind: "skill", values: {em_cnat_red: "1.0", em_cnat_blue: "2.0"},
    revision: "old", references: [2, 3]};
  const admin = createAdmin();
  admin.post = vi.fn().mockRejectedValueOnce(new Error("conflict"))
    .mockResolvedValueOnce({values: {...effect.values, em_cnat_red: "3.5"}, revision: "next", skill_revisions: {}});
  const wrapper = mount(SkillEffect, {props: {effect}, global: {provide: {admin}}});
  expect(wrapper.text()).toContain("尚未验证");
  expect(wrapper.text()).toContain("2 条记录共用");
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
