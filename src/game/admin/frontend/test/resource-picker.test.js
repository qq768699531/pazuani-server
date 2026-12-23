import "./filters.js";
import { expect, it } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ResourcePicker from "../src/shared/ResourcePicker.vue";

it("closes a model preview without committing or retaining the temporary choice", async () => {
  const admin = {request: async () => ({items: [{id: 7, images: [], selectable: true}], total: 1})};
  const page = mount(ResourcePicker, {props: {kind: "model", value: 3}, global: {provide: {admin}}});
  await page.get(".resource-trigger").trigger("click");
  await flushPromises();
  await page.get('[data-choice="7"]').trigger("click");
  const close = page.get('dialog button[aria-label="关闭"]');
  expect(close.text()).toContain("关闭");
  await close.trigger("click");
  expect(page.find("dialog").exists()).toBe(false);
  expect(page.emitted("choose")).toBeUndefined();
  expect(page.get(".resource-trigger").attributes("data-value")).toBe("3");
  await page.get(".resource-trigger").trigger("click");
  await flushPromises();
  expect(page.get('[data-choice="7"]').attributes("aria-pressed")).toBe("false");
  page.unmount();
});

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

it("renders only one page of a large character catalog and finds the last entry", async () => {
  const choices = Array.from({length: 10000}, (_, i) => ({id: i+1, name: "武将" + (i+1)}));
  const page = mount(ResourcePicker, {
    props: {label: "武将", kind: "character", choices}, global: {provide: {admin: {}}}
  });
  expect(page.find("select").exists()).toBe(false);
  expect(page.findAll("[data-choice]")).toHaveLength(0);
  await page.get(".resource-trigger").trigger("click");
  await flushPromises();
  expect(page.findAll("[data-choice]")).toHaveLength(20);
  await page.get("input[type=search]").setValue("武将10000");
  expect(page.findAll("[data-choice]")).toHaveLength(1);
  await page.get('[data-choice="10000"]').trigger("click");
  expect(page.emitted("choose")).toEqual([[10000]]);
  page.unmount();
});
