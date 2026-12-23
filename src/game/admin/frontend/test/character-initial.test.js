import "./filters.js";
import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import CharacterInitialValues from "../src/characters/CharacterInitialValues.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); });

it("previews registered models but only saves an eligible model", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({total: 2, items: [
    {id: 2, images: ["avatar"], selectable: false}, {id: 3, images: [], selectable: true},
  ]});
  admin.post = vi.fn().mockResolvedValue({values: {model_id: "3"}, revision: "next"});
  const wrapper = mount(CharacterInitialValues, {props: {id: 1, values: {model_id: "1"},
    revision: "old", awakeModelId: 0}, global: {provide: {admin}}});
  await wrapper.get("button").trigger("click");
  await flushPromises();
  const choices = wrapper.findAll("[aria-pressed]");
  await choices[0].trigger("click");
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/resources/model/2/avatar");
  expect(wrapper.findAll("button").at(-1).element.disabled).toBe(true);
  await choices[1].trigger("click");
  await wrapper.findAll("button").at(-1).trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenCalledWith("/admin/api/character-initial-values",
    {id: 1, expected: "old", changes: {model_id: "3"}});
  wrapper.unmount();
});

it("retains failed initial-value edits and retries without losing newer input", async () => {
  vi.useFakeTimers();
  const values = {model_id: "1", hp_up: "0", atk_up: "0", rec_up: "0", lv: "0", cost: "0"};
  const admin = createAdmin();
  let release;
  admin.post = vi.fn().mockRejectedValueOnce(new Error("conflict"))
    .mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockResolvedValueOnce({values: {...values, hp_up: "3"}, revision: "last"});
  const wrapper = mount(CharacterInitialValues, {props: {id: 1, values, revision: "old", awakeModelId: 0},
    global: {provide: {admin}}});
  await wrapper.setProps({activeTab: "awakening"});
  const input = wrapper.get("#detail-panel-awakening input");
  await input.setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.status.value).toContain("conflict");
  expect(input.element.value).toBe("2");
  await vi.advanceTimersByTimeAsync(5000);
  await input.setValue("3");
  release({values: {...values, hp_up: "2"}, revision: "next"});
  await flushPromises();
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/character-initial-values", {
    id: 1, changes: {hp_up: "3"}, expected: "next",
  });
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});
