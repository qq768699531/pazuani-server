import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Skills from "../src/skills/Skills.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("loads only specials, keeps enum search and excludes ordinary presets", async () => {
  const fetch = vi.fn(async () => ({ok: true, json: async () => ({
    records: [{id: 12, kind: "special", name: "Custom", description: "Text", param: {em_geo: 1}},
      {id: 9, kind: "skill", name: "Hidden", param: {em_cnattypeid: 1}}],
    effects: [], indexes: {special: [0]}, missing_skills: [1],
    special_rules: [{name: "一閃", symbol: "ISSEN"}],
  })}));
  vi.stubGlobal("fetch", fetch);
  const wrapper = mount(Skills, {props: {kind: "special"}, global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  expect(fetch.mock.calls[0][0]).toBe("/admin/api/specials");
  expect(wrapper.text()).toContain("一閃");
  expect(wrapper.text()).not.toContain("Hidden");
  expect(wrapper.text()).not.toContain("补齐");
  await wrapper.find('input[type="search"]').setValue("issen");
  expect(wrapper.text()).not.toContain("没有匹配记录");
  wrapper.unmount();
});

it("adds only the missing skill types after confirmation", async () => {
  const writes = [];
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url, options) => {
    if (options) writes.push([url, JSON.parse(options.body)]);
    return {ok: true, json: async () => ({records: [], effects: [], missing_skills: writes.length ? [] : [0, 126],
      indexes: {skill: [0, 126], special: []}})};
  }));
  const wrapper = mount(Skills, {global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  await wrapper.findAll("button").find(b => b.text().includes("补齐")).trigger("click");
  await flushPromises();
  expect(writes).toEqual([["/admin/api/skill-presets", {expected: [0, 126]}]]);
  expect(wrapper.text()).not.toContain("补齐 2 种");
  wrapper.unmount();
});

it("copies and deletes only on confirmed explicit operations", async () => {
  vi.useFakeTimers();
  const rows = [{id: 2, kind: "special", name: "Skill", description: "Text",
    revision: "r", param: {em_geo: 1}}];
  const writes = [];
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (options) {
      writes.push(JSON.parse(options.body));
      if ("source_id" in writes.at(-1)) rows.push({...rows[0], id: 99, revision: "new"});
      else rows.pop();
      return {ok: true, json: async () => ({})};
    }
    return {ok: true, json: async () => ({records: [...rows], indexes: {skill: [55], special: [0]}})};
  }));
  const wrapper = mount(Skills, {props: {kind: "special"}, global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  await wrapper.find("select").setValue("special:2");
  await wrapper.find('input[type="number"]').setValue("99");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  await wrapper.findAll("button").find(button => button.text() === "确认新增").trigger("click");
  await flushPromises();
  expect(writes[0]).toEqual({id: 99, kind: "special", source_id: 2, expected: "r"});
  await wrapper.findAll("button").filter(button => button.text() === "删除").at(-1).trigger("click");
  await flushPromises();
  expect(writes[1]).toEqual({id: 99, kind: "special", expected: "new"});
  expect(confirm).toHaveBeenCalledTimes(2);
  wrapper.unmount();
});

it("disables editing while an explicit operation is in flight", async () => {
  const rows = [{id: 2, kind: "special", name: "Skill", description: "Text",
    revision: "r", param: {em_geo: 1}}];
  let release;
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (options) await new Promise(resolve => { release = resolve; });
    return {ok: true, json: async () => ({records: rows, indexes: {skill: [55], special: [0]}})};
  }));
  const wrapper = mount(Skills, {props: {kind: "special"}, global: {provide: {admin: createAdmin(() => {})}}});
  await flushPromises();
  await wrapper.find("select").setValue("special:2");
  await wrapper.find('input[type="number"]').setValue("99");
  await wrapper.findAll("button").find(button => button.text() === "确认新增").trigger("click");
  expect(wrapper.find('input[maxlength="100"]').element.disabled).toBe(true);
  release();
  await flushPromises();
  expect(wrapper.find('input[maxlength="100"]').element.disabled).toBe(false);
  wrapper.unmount();
});

it("updates only the edited skill revision after saving its effect", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  const rows = [2, 3].map(id => ({id, kind: "skill", name: "Skill", description: "Text",
    revision: `old${id}`, param: {em_cnattypeid: 56}}));
  const effects = rows.map(({id}) => ({id, kind: "skill", revision: "effect-old",
    values: {em_cnattypeid: "56"}}));
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (options) {
      writes.push(JSON.parse(options.body));
      return {ok: true, json: async () => writes.length === 1 ?
        {values: {em_cnattypeid: "57"}, revision: "effect-new",
          skill_revisions: {"2": "new2"}} : {}};
    }
    return {ok: true, json: async () => ({records: rows, effects, indexes: {skill: [55, 56], special: []}})};
  }));
  const wrapper = mount(Skills, {global: {provide: {admin: createAdmin()}}});
  await flushPromises();
  expect(wrapper.find("details").exists()).toBe(false);
  await wrapper.findAll("button").find(button => button.text() === "编辑效果").trigger("click");
  await flushPromises();
  expect(wrapper.find("details").element.open).toBe(true);
  expect(wrapper.text()).not.toMatch(/共享|共用|关联技能/);
  expect(wrapper.find("textarea").exists()).toBe(false);
  await wrapper.find("details input").setValue("57");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes[0]).toEqual({id: 2, kind: "skill", changes: {em_cnattypeid: "57"}, expected: "effect-old"});
  await wrapper.findAll("button").find(button => button.text() === "技能列表").trigger("click");
  await flushPromises();
  await wrapper.findAll("button").filter(button => button.text() === "删除").at(-1).trigger("click");
  await flushPromises();
  expect(writes[1]).toEqual({id: 3, kind: "skill", expected: "old3"});
  wrapper.unmount();
});

it("paginates and waits for edits before leaving the skill table", async () => {
  vi.useFakeTimers();
  const rows = Array.from({length: 23}, (_, i) => ({id: i + 1, kind: "skill",
    name: "Skill " + i, description: "Text", param: {em_cnattypeid: 1}}));
  const effects = rows.map(row => ({id: row.id, kind: "skill",
    references: [row.id], values: {em_cnattypeid: "1"}}));
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({records: rows, effects}));
  admin.post = vi.fn(async () => ({revision: "new"}));
  const wrapper = mount(Skills, {global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.text()).not.toMatch(/刷新|复制|确认新增/);
  expect(wrapper.findAll("tbody tr")).toHaveLength(10);
  await wrapper.find("tbody input").setValue("Edited");
  await wrapper.find('[aria-label="页码"]').setValue("3");
  await wrapper.find("form.page-jump").trigger("submit");
  expect(wrapper.findAll("tbody tr")).toHaveLength(10);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(wrapper.findAll("tbody tr")).toHaveLength(3);
  expect(admin.post).toHaveBeenCalledTimes(1);
  const click = async label => {
    await wrapper.findAll("button").find(b => b.text() === label).trigger("click");
    await flushPromises();
  };
  await click("技能效果");
  expect(wrapper.findAll("details")).toHaveLength(10);
  await click("下一页");
  expect(wrapper.text()).toContain("第 2 / 3 页");
  await click("技能列表");
  expect(wrapper.text()).toContain("第 3 / 3 页");
  await wrapper.findAll("button").filter(b => b.text() === "编辑效果").at(-1).trigger("click");
  await flushPromises();
  expect(wrapper.text()).toContain("第 3 / 3 页");
  expect(wrapper.findAll("details").at(-1).element.open).toBe(true);
  await click("技能列表");
  await wrapper.find('input[type="search"]').setValue("Edited");
  await flushPromises();
  expect(wrapper.findAll("tbody tr")).toHaveLength(1);
  expect(wrapper.find("tbody input").element.value).toBe("Edited");
  wrapper.unmount();
});
