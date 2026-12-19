import { afterEach, expect, it, vi } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import CharacterStatistics from "../src/characters/CharacterStatistics.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("retains a failed edit and retries it on the five-second autosave", async () => {
  vi.useFakeTimers();
  const values = {em_hpmini: "1", em_hpmax: "2", em_atmini: "3",
    em_atmax: "4", em_remini: "5", em_remax: "6", em_maxlv: "10"};
  const post = vi.fn().mockRejectedValueOnce(new Error("conflict"))
    .mockResolvedValueOnce({values: {...values, em_hpmini: "4294967296"}, revision: "next"});
  const admin = createAdmin();
  admin.post = post;
  const wrapper = mount(CharacterStatistics, {props: {id: 1, values, revision: "old"},
    global: {provide: {admin}}});
  await wrapper.find("input").setValue("4294967296");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.status.value).toContain("conflict");
  expect(wrapper.find("input").element.value).toBe("4294967296");
  expect(admin.queue.pending()).toBe(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(post).toHaveBeenLastCalledWith("/admin/api/character-statistics", {
    id: 1, changes: {em_hpmini: "4294967296"}, expected: "old",
  });
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});

it("submits a changed level cap as part of the statistics revision", async () => {
  vi.useFakeTimers();
  const values = {em_hpmini: "1", em_hpmax: "2", em_atmini: "3",
    em_atmax: "4", em_remini: "5", em_remax: "6", em_maxlv: "10"};
  const post = vi.fn().mockResolvedValue({values: {...values, em_maxlv: "20"}, revision: "next"});
  const admin = createAdmin();
  admin.post = post;
  const wrapper = mount(CharacterStatistics, {props: {id: 1, values, revision: "old"},
    global: {provide: {admin}}});
  await wrapper.findAll("label").find(label => label.text() === "等级上限").find("input").setValue("20");
  await vi.advanceTimersByTimeAsync(5000);
  expect(post).toHaveBeenCalledWith("/admin/api/character-statistics", {
    id: 1, changes: {em_maxlv: "20"}, expected: "old",
  });
  wrapper.unmount();
});

it("saves raw growth rates and carries the revision across in-flight edits", async () => {
  vi.useFakeTimers();
  const values = {em_hpmini: "1", em_hpmax: "2", em_atmini: "3", em_atmax: "4",
    em_remini: "5", em_remax: "6", em_hprate: "1.0", em_atrate: "1.0",
    em_rerate: "1.0", em_defrate: "1.0", em_maxlv: "10"};
  const admin = createAdmin();
  let release;
  admin.post = vi.fn().mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockResolvedValueOnce({values: {...values, em_hprate: "3.0"}, revision: "last"});
  const wrapper = mount(CharacterStatistics, {props: {id: 1, values, revision: "old"},
    global: {provide: {admin}}});
  const input = wrapper.get('label[title="em_hprate"] input');
  await input.setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  await input.setValue("3");
  release({values: {...values, em_hprate: "2.0"}, revision: "next"});
  await flushPromises();
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/character-statistics", {
    id: 1, changes: {em_hprate: "3"}, expected: "next",
  });
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});
