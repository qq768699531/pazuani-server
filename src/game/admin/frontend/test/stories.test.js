import { afterEach, expect, it, vi } from "vitest";
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import Stories from "../src/Stories.vue";
import { createAdmin } from "../src/context.js";
import { applyFilters, filterDialog, chooseResource } from "./filters.js";

enableAutoUnmount(afterEach);
const request = vi.fn(), post = vi.fn();
const mountAtlas = () => mount(Stories, {global: {provide: {admin: {...createAdmin(), request, post}}}});

it("searches actor names and dialogue and opens the matched model", async () => {
  request.mockResolvedValue({actors: {475: {name: "牛若丸", model_id: 514}}, items: [
    {id: 101, group: "A", stages: [], actors: [], dialogue: [{speaker: -1, text: "開幕"}]},
    {id: 201, group: "B", stages: [{stage: "続編", slot: "start_event_id", requires: [[105, 1]]}],
      actors: [475], dialogue: [{speaker: 0, label: "全員", text: "集合"}]},
  ]});
  const page = mountAtlas();
  await flushPromises();
  await page.findAll(".detail-tabs button")[2].trigger("click");
  expect(page.text()).toContain("旁白");
  await page.findAll(".detail-tabs button")[0].trigger("click");
  for (const word of ["牛若丸", "集合", "475", "201"]) {
    await applyFilters(page, {search: word});
    expect(page.text()).toContain("需完成 105 开场");
    await page.findAll(".detail-tabs button")[2].trigger("click");
    expect(page.text()).toContain("全員");
    await page.findAll(".detail-tabs button")[0].trigger("click");
  }
  await page.findAll(".detail-tabs button")[1].trigger("click");
  expect(page.get("fieldset").text()).toContain("牛若丸");
  expect(page.findAll("fieldset input").map(input => input.attributes("type"))).toEqual(["number"]);
  await page.get(".model").trigger("click");
  expect(page.emitted("open")[0]).toEqual(["models", 514]);
  await applyFilters(page, {group: "A"});
  expect(page.text()).toContain("没有匹配记录");
});

it("shares filtering, sorting, page navigation and selection with the text atlas", async () => {
  request.mockResolvedValue({actors: {475: {name: "牛若丸", model_id: 514}},
    items: Array.from({length: 25}, (_, i) => ({
      id: 101 + i, group: i < 10 ? "A" : "B", frames: 50 + i, stages: [],
      actors: i % 2 ? [475] : [], dialogue: [{speaker: -1, text: "台词" + i}],
    }))});
  const page = mountAtlas();
  await flushPromises();
  const detail = () => page.get('[aria-label="剧情详情"] h2').text();
  expect(page.findAll(".atlas-list tbody tr")).toHaveLength(20);
  await page.get(".paging button:nth-child(3)").trigger("click");
  await flushPromises();
  expect(detail()).toContain("121");
  await applyFilters(page, {id_min: 106, id_max: 112, group: "A", frames_min: 57, count_max: 1});
  const filters = await filterDialog(page);
  await chooseResource(filters.get(".resource-picker"), 475);
  await filters.get("form").trigger("submit");
  await flushPromises();
  expect(page.findAll(".atlas-list tbody tr")).toHaveLength(2);
  expect(detail()).toContain("108");
  const sort = '[aria-label="按事件 ID排序"]';
  await page.get(sort).trigger("click");
  await page.get(sort).trigger("click");
  expect(page.get(".atlas-list tbody tr").text()).toContain("110");
  const dialog = await filterDialog(page);
  await dialog.get(".btn-link").trigger("click");
  await flushPromises();
  expect(page.get(".paging").text()).toContain("第 1 / 2 页");
  page.getComponent({name: "AtlasLayout"}).vm.$emit("resizePage", 5, 2);
  await flushPromises();
  expect(page.findAll(".atlas-list tbody tr")).toHaveLength(5);
  expect(page.get(".paging").text()).toContain("第 2 / 5 页");
});

it("saves changes across tabs and resets the draft after saving", async () => {
  const stage = {part: 102, stage: "物語 102", slot: "start_event_id", requires: [[101, 1]]};
  const row = {id: 102, stages: [stage], actors: [], dialogue: [{line: 1, frame: 2, speaker: -1, text: "原文"}]};
  request.mockResolvedValue({revision: 0, actors: {}, items: [row]});
  post.mockResolvedValue({revision: 1, actors: {}, items: [{...row,
    stages: [{...stage, stage: "新章", requires: [[101, 1]]}], dialogue: [{...row.dialogue[0], text: "新台词"}]}]});
  const page = mountAtlas();
  await flushPromises();
  expect(page.text()).not.toContain("刷新");
  await page.get("fieldset input").setValue("新章");
  await page.findAll(".detail-tabs button")[2].trigger("click");
  await page.get("textarea").setValue("新台词");
  await page.findAll(".detail-tabs button")[3].trigger("click");
  expect(page.find("fieldset button").exists()).toBe(false);
  expect(page.get("fieldset").text()).toContain("剧情 101");
  await page.get(".atlas-actions .btn-primary").trigger("click");
  await flushPromises();
  expect(post).toHaveBeenCalledWith("/admin/api/stories", {event: 102, expected: 0, actors: {},
    stages: [{part: 102, name: "新章", requires: [[101, 1]]}], dialogue: {layers: [], lines: [
      {frame: 2, speaker: -1, label: null, style: null, text: "新台词"}]}});
  expect(page.get(".atlas-actions .btn-primary").element.disabled).toBe(true);
  expect(page.get("h3").text()).toBe("新章");
  expect(page.get(".atlas-list").text()).toContain("新章");
  expect(page.get(".atlas-list").text()).not.toContain("新台词");
});

it("inserts a frame across dialogue and effects and edits the timeline before saving", async () => {
  const layer = {kind: "11", params: {}, text: "", start: 1, end: 3, expanded: true,
    keys: [{track: "16", frame: 1, value: "1"}]};
  const row = {id: 101, stages: [], actors: [], frames: 3, layers: [layer],
    dialogue: [0, 1].map(frame => ({frame, speaker: -1, text: "原文" + frame}))};
  const data = {revision: 0, actors: {}, items: [row]};
  request.mockResolvedValue(data);
  post.mockResolvedValue(data);
  const page = mountAtlas();
  await flushPromises();
  const click = text => page.findAll("button").find(b => b.text() === text).trigger("click");
  await click("剧情对白");
  await click("下方插入");
  await page.findAll("textarea")[1].setValue("插入");
  await click("删除对白");
  await click("演出时间轴");
  await page.get(".key-row input:not([type])").setValue("2");
  await chooseResource(page.findAll(".resource-picker").find(p => p.find('[aria-label="选择新增类型"]').exists()), 1);
  await click("新增轨道");
  await click("＋背景 ID");
  await click("删除关键帧");
  await click("删除轨道");
  await page.get(".atlas-actions .btn-primary").trigger("click");
  await flushPromises();
  const script = post.mock.calls.at(-1)[1].dialogue;
  expect(script.frames).toBe(4);
  expect(script.lines.map(l => [l.frame, l.text])).toEqual([[1,"插入"],[2,"原文1"]]);
  expect(script.layers).toEqual([{...layer, start: 2, end: 4, keys: [{frame: 2, track: "16", value: "2"}]}]);
});
