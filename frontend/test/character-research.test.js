import { expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import CharacterResearch from "../src/characters/CharacterResearch.vue";
import CharacterSources from "../src/characters/CharacterSources.vue";
import PortraitMatch from "../src/characters/PortraitMatch.vue";

it("loads portrait evidence by model without claiming the reference book number", async () => {
  const panel = mount(CharacterSources, {props: {number: 7179, model: 10006, name: "ふなっしー"}});
  const match = panel.get('[aria-label="立绘比对"]');
  expect(match.text()).toContain("参照模型 5004");
  expect(match.text()).toContain("参照形态 No.732");
  expect(panel.text()).not.toContain("旧图鉴 No.732");
  expect(panel.text()).not.toContain("暂无匹配的网页来源");
  await panel.setProps({model: 4919, number: 3933});
  expect(panel.text()).toContain("描述暂名");
  expect(panel.text()).not.toContain("参照形态 No.732");
  panel.unmount();
});

it("distinguishes mirrored artwork, same-direction artwork and related forms", async () => {
  const panel = mount(PortraitMatch, {props: {match: {source: 5004, mirrored: true, name: "ふなっしー"}}});
  expect(panel.text()).toContain("镜像立绘推定");
  expect(panel.text()).toContain("测试兼容");
  expect(panel.text()).toContain("参照模型 5004");
  expect(panel.get("details").text()).toContain("参照形态 No.732");
  expect(panel.get("details").text()).toContain("觉醒 1 · 金運上昇なっしー!");
  expect(panel.find('a[href*="puzani.wiki.fc2.com"]').exists()).toBe(true);
  expect(panel.find('a[href*="app.famitsu.com"]').exists()).toBe(true);
  await panel.setProps({match: {source: 5179, mirrored: false, name: "チュッパンダ"}});
  expect(panel.text()).toContain("同立绘推定");
  expect(panel.text()).not.toContain("No.732");
  expect(panel.get('a[href$="/5179/portrait"]').text()).toContain("参照模型 5179");
  expect(panel.text()).toContain("活动海报");
  expect(panel.get("details").text()).toContain("常时 · キャンディパンダ LV1");
  await panel.setProps({match: {source: 5179, name: "同组形态", note: "仅比对配色"}});
  expect(panel.text()).toContain("仅比对配色");
  expect(panel.find("details").exists()).toBe(false);
  expect(panel.text()).not.toContain("キャンディパンダ");
  panel.unmount();
});

it("keeps the printed quest number as a note only on the corrected chest entry", async () => {
  const panel = mount(CharacterSources, {props: {number: 4607, model: 7245}});
  expect(panel.text()).not.toContain("チュート丸と宝箱");
  await panel.setProps({number: 4697, model: 7340});
  expect(panel.text()).toContain("チュート丸と宝箱");
  expect(panel.text()).toContain("探索表原记 No.4607，经确认更正为 No.4697");
  panel.unmount();
  const search = mount(CharacterResearch);
  search.element.open = true;
  await search.trigger("toggle");
  await search.get("input").setValue("4607");
  expect(search.text()).not.toContain("チュート丸と宝箱");
  await search.get("input").setValue("4697");
  expect(search.text()).toContain("No.4697 チュート丸と宝箱");
  expect(search.text()).toContain("ウォークプラスLV1[+30]");
  search.unmount();
});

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
