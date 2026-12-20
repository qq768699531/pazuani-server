import "./filters.js";
import { expect, it } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ResourcePicker from "../src/shared/ResourcePicker.vue";

it("pages, searches and preserves instance values and selection restrictions", async () => {
  const choices = Array.from({length: 23}, (_, id) => ({
    id, value: id + ":7", name: "武将" + id, selectable: id !== 21,
  }));
  const page = mount(ResourcePicker, {
    props: {label: "武将", kind: "character", choices, value: "22:7"},
    global: {provide: {admin: {}}},
  });
  await page.get(".resource-trigger").trigger("click");
  await flushPromises();
  expect(page.findAll("[data-choice]")).toHaveLength(20);
  await page.findAll("button").find(b => b.text() === "下一页").trigger("click");
  expect(page.get('[data-choice="21:7"]').element.disabled).toBe(true);
  expect(page.get('[data-choice="22:7"]').attributes("aria-pressed")).toBe("true");
  await page.get("input").setValue("武将14");
  expect(page.findAll("[data-choice]")).toHaveLength(1);
  await page.get('[data-choice="14:7"]').trigger("click");
  expect(page.emitted("choose")).toEqual([["14:7"]]);
  expect(page.find("dialog").exists()).toBe(false);
  page.unmount();
});
