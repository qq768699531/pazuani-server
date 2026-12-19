import { expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import CharacterResearch from "../src/characters/CharacterResearch.vue";

it("finds collection records without opening a model and preserves source thresholds", async () => {
  const panel = mount(CharacterResearch);
  panel.element.open = true;
  await panel.trigger("toggle");
  await panel.get("input").setValue("５３８２");
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.text()).toContain("炭鉱夫・龍造寺隆信 · 6星 · 炎");
  expect(panel.text()).toContain("LV3[+10]（大）");
  await panel.get("input").setValue("5647");
  expect(panel.text()).toContain("[+0]");
  await panel.get("input").setValue("建礼門院");
  expect(panel.text()).toContain("属性待核");
  expect(panel.find("img").exists()).toBe(false);
});

it("looks up the selected collection number independently of model ID", async () => {
  const panel = mount(CharacterResearch, { props: { collectionNo: 5382 } });
  panel.element.open = true;
  await panel.trigger("toggle");
  await panel.get("button").trigger("click");
  expect(panel.get("input").element.value).toBe("No.5382");
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.get("article").text()).toContain("炭鉱夫・龍造寺隆信");
  await panel.setProps({collectionNo: 5647});
  expect(panel.get("input").element.value).toBe("No.5647");
  expect(panel.get("article").text()).toContain("秋の国の貴族");
  await panel.get("input").setValue("No.538");
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.get("article").text()).toContain("No.538 牛若丸＋");
  expect(panel.get("article").text()).not.toContain("No.5382");
  await panel.get("input").setValue("No.53820");
  expect(panel.findAll("article")).toHaveLength(0);
});
