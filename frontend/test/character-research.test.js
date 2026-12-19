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
  expect(panel.text()).toContain("ウォークプラスLV1[+30]");
  const search = panel.getComponent(CharacterResearch);
  search.element.open = true;
  await search.trigger("toggle");
  for (const term of ["4607", "4697", "チュート丸と宝箱"]) {
    await search.get("input").setValue(term);
    expect(search.text()).not.toContain("チュート丸と宝箱");
  }
  panel.unmount();
});

it("keeps matched skills and thresholds on the source card and out of search", async () => {
  const panel = mount(CharacterSources, {props: {number: 5382, model: 8107, name: "炭鉱夫・龍造寺隆信"}});
  const search = panel.getComponent(CharacterResearch);
  search.element.open = true;
  await search.trigger("toggle");
  expect(panel.get("article").text()).toMatch(/炭鉱夫・龍造寺隆信\s+· 6 星\s+· 炎/);
  expect(panel.get("article").text()).toContain("觉醒 1 · マグマプロテクションLV3[+10]（大）");
  expect(panel.get("article").text()).toContain("觉醒 3 · マグマプロテクションLV5[+99]");
  expect(search.text()).not.toContain("查看当前图鉴号");
  for (const term of ["５３８２", "炭鉱夫・龍造寺隆信", "No.5918"]) {
    await search.get("input").setValue(term);
    expect(search.findAll("article")).toHaveLength(0);
  }
  await panel.setProps({number: 5918, model: 8685, name: "夏の国の貴族・遠山金四郎"});
  expect(panel.get("article").text()).toContain("氷嵐聖の休息LV1[+0]");
  expect(panel.get("article").text()).toContain("氷 拟合×0.95 / 嵐 拟合×0.95 / 聖 拟合×0.95");
  await search.get("input").setValue("5647");
  expect(search.get("article").text()).toContain("[+0]");
  await search.get("input").setValue("建礼門院");
  expect(search.text()).toContain("属性待核");
  expect(search.find("img").exists()).toBe(false);
  panel.unmount();
});

it("filters each form independently and follows the current number only for shortcut searches", async () => {
  const panel = mount(CharacterResearch, {props: {collectionNo: "1395"}});
  panel.element.open = true;
  await panel.trigger("toggle");
  await panel.get("button").trigger("click");
  expect(panel.get("input").element.value).toBe("No.1395");
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.text()).toContain("母・お市");
  expect(panel.text()).not.toContain("武振彦命・伊達政宗");
  await panel.setProps({collectionNo: 1026});
  expect(panel.get("input").element.value).toBe("No.1026");
  expect(panel.findAll("article")).toHaveLength(2);
  expect(panel.text()).toContain("維新の三傑・大久保利通＋");
  expect(panel.text()).toContain("一休宗純");
  await panel.setProps({collectionNo: 5382});
  expect(panel.find("button").exists()).toBe(false);
  expect(panel.findAll("article")).toHaveLength(0);
  await panel.get("input").setValue("Ｎｏ．０５６４７");
  await panel.setProps({collectionNo: 1395});
  expect(panel.get("input").element.value).toBe("Ｎｏ．０５６４７");
  expect(panel.get("article").text()).toContain("秋の国の貴族");
  await panel.get("input").setValue("No.564");
  expect(panel.findAll("article")).toHaveLength(0);
  panel.unmount();
});

it("keeps unresolved guide conflicts searchable without duplicating the matched quest", async () => {
  const panel = mount(CharacterResearch);
  panel.element.open = true;
  await panel.trigger("toggle");
  await panel.get("input").setValue("No.4626");
  expect(panel.findAll("article")).toHaveLength(1);
  expect(panel.text()).toContain("島津宗家・島津貴久");
  expect(panel.text()).not.toContain("第五軍団騎士・加藤清正");
  await panel.get("input").setValue("姫いしきりん");
  expect(panel.get('a[href*="artwork.php"]').attributes("href")).toBe("https://home.gamer.com.tw/artwork.php?sn=2211580");
  expect(panel.text()).toContain("笑顔と癒し");
  expect(panel.text()).not.toContain("No.");
  panel.unmount();
});

it("links the grace guide and numbered icon evidence without treating evolution stats as base values", async () => {
  const panel = mount(CharacterSources, {props: {number: 5072, name: "達人の浜勝負"}});
  const forum = "https://forum.gamer.com.tw/C.php?bsn=23829&snA=";
  expect(panel.get('a[href$="snA=223"]').attributes("href")).toBe(forum + "223");
  expect(panel.get('a[href$="snA=224"]').text()).toContain("合战表");
  expect(panel.text()).toContain("常时 · 神気攻化・嵐 LV4");
  expect(panel.text()).toContain("觉醒 3 · 金太鼓寄せ鈴 LV3 [+35]");
  await panel.setProps({number: 2797, model: 1673, name: "北方神獣・玄武"});
  const card = panel.get("article");
  expect(card.get("a").attributes("href")).toBe(forum + "229");
  expect(card.text()).toContain("截图 No.2797");
  expect(card.text()).toContain("北方神獣・玄武");
  expect(card.text()).toContain("Cost 31");
  expect(card.text()).toContain("比对模型 1673");
  expect(card.text()).not.toMatch(/初始 HP|满级 HP/);
  expect(card.get('a[href$="41289453093c19bcb3ba096129eedc62.JPG"]').text()).toContain("图鉴截图");
  expect(card.get('a[href$="8ac221c7ffc594697777d9b49b7ab6fc.JPG"]').text()).toContain("进化画面");
  const search = panel.getComponent(CharacterResearch);
  search.element.open = true;
  await search.trigger("toggle");
  for (const term of ["No.2797", "No.904", "No.1824", "No.3238", "No.1937", "No.2067", "No.4013", "No.4016", "No.828"]) {
    await search.get("input").setValue(term);
    expect(search.findAll("article")).toHaveLength(0);
  }
  panel.unmount();
});

it("shows numbered observations and supplementary skill evidence on the matched card", async () => {
  const panel = mount(CharacterSources, {props: {number: 937, model: 1175, name: "天草四郎"}});
  const card = panel.get("article");
  expect(card.text()).toContain("Lv45 画面 HP 1610 · 攻击 1453 · 回复 112");
  expect(card.text()).not.toMatch(/初始 HP|满级 HP/);
  expect(card.text()).toContain("觉醒 1 · 聖の休息LV1");
  expect(card.get('a[href$="a79c90ca18f5d28a8104da0ad107c8e7.PNG"]').text()).toContain("觉醒栏");
  await panel.setProps({number: 1824, model: 2337, name: "無頼力士・雷電"});
  expect(panel.get("article").text()).toContain("比对模型 2337");
  expect(panel.get("article").text()).toContain("初始 HP 2346");
  expect(panel.text()).not.toContain("翠嵐の島津貴久");
  panel.unmount();
});

it("shows the old screenshot only with the reviewed current form", async () => {
  const panel = mount(CharacterSources, { props: { number: 824, model: 5023, name: "しまねっこ" } });
  expect(panel.text()).toContain("截图 No.828");
  expect(panel.text()).toContain("截图 No.824");
  expect(panel.text()).toContain("FC2 原记 No.828");
  await panel.setProps({ number: 828, model: 100, name: "別名" });
  expect(panel.text()).not.toContain("しまねっこ");
  panel.unmount();
});
