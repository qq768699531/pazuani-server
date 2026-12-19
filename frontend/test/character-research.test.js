import { expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import CharacterResearch from "../src/characters/CharacterResearch.vue";

it("finds unbound records without opening a model and preserves source thresholds", async () => {
  const panel = mount(CharacterResearch, { props: { search: "５３８２" } });
  expect(panel.get("details").element.open).toBe(true);
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.text()).toContain("炭鉱夫・龍造寺隆信 · 6星 · 炎");
  expect(panel.text()).toContain("LV3[+10]（大）");
  await panel.setProps({ search: "5647" });
  expect(panel.text()).toContain("[+0]");
  await panel.setProps({ search: "建礼門院" });
  expect(panel.text()).toContain("属性待核");
  expect(panel.find("img").exists()).toBe(false);
});
