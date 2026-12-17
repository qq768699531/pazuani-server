import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import CharacterInitialValues from "../src/characters/CharacterInitialValues.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); });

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
  const input = wrapper.findAll("input").at(1);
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
