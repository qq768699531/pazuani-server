import { applyFilters, chooseResource } from "./filters.js";
import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Skills from "../src/skills/Skills.vue";
import { skillSource } from "../src/skills/skillSource.js";
import { skill_types as families, poster_skills as posters } from "../src/characters/sources.js";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("distinguishes original images, same-family evidence and unverified announcements", () => {
  expect(skillSource("登用の達人LV5")).toMatchObject({title: "原图", url: expect.stringContaining("bahamut.com.tw")});
  expect(skillSource("反擊の名人LV2").title).toBe("原图");
  expect(skillSource("小夜時雨の太刀LV2")).toMatchObject({note: "同类技能推定", title: expect.stringContaining("五月雨の太刀")});
  expect(skillSource("幻惑戦法LV4").note).toBe("效果与类型待核");
  expect(skillSource("火の刀・不明LV1")).toBeUndefined();
});

it("links every reviewed family, poster and spelling variant to its evidence", () => {
  const labels = new Set(Object.keys(families));
  for (const [label, row] of Object.entries(posters)) {
    labels.add(label);
    if (row.wikiName) labels.add(row.wikiName);
  }
  for (const label of labels) expect(skillSource(label)?.url, label).toMatch(/^https:\/\//);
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

function skillTypes(count = 2) {
  return Array.from({length: count}, (_, id) => ({
    id, name: ["強化", "軽減"][id] || "Type " + id, description: "Rule " + id, kind: "skillType",
  }));
}

function atlas(kind = "skill", effectsOnly = false, focus) {
  const special = kind === "special";
  const field = special ? "em_geo" : "em_cnattypeid";
  const records = Array.from({length: 23}, (_, i) => ({
    id: i + 1, kind, name: "Name " + (i + 1), description: "Text",
    revision: "r" + i, param: {[field]: 1},
  }));
  const effects = records.map(({id}) => ({id, kind, references: [id], revision: "e" + id, values: {[field]: "1"}}));
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({records, effects, skill_types: skillTypes(), skill_examples: {0: "炎の休息"}, skill_names: ["強化", "軽減"],
    special_rules: [{name: "一閃", symbol: "ISSEN", rate: 1, shape: ["####"]},
      {name: "兜割", symbol: "KABUTOWARI", rate: 1, shape: ["#", "#", "#", "#"]}]}));
  admin.post = vi.fn(async (_, body) => body.changes
    ? {values: body.changes, revision: "new", skill_revisions: {[body.id]: "updated"}} : {revision: "saved"});
  const wrapper = mount(Skills, {props: {kind, effectsOnly, focus}, global: {provide: {admin}}});
  return {wrapper, admin};
}

for (const kind of ["skill", "special"]) {
  it(`opens the selected ${kind} in the right panel and saves before switching`, async () => {
    vi.useFakeTimers();
    const {wrapper, admin} = atlas(kind);
    await flushPromises();
    expect(admin.request).toHaveBeenCalledWith(`/admin/api/${kind}s`);
    expect(wrapper.text()).not.toMatch(/刷新|复制|批量|共享/);
    expect(wrapper.findAll("tbody tr")).toHaveLength(10);
    expect(wrapper.findAll("section")).toHaveLength(2);
    expect(wrapper.findAll(".effect-fields")).toHaveLength(1);
    const name = () => wrapper.get(".record-text input[maxlength='100']");
    const detail = wrapper.get(".layout > section:last-child").element;
    const nameField = name().element;
    detail.scrollTop = 115;
    await name().setValue("Edited");
    if (kind === "special") {
      await wrapper.get(".effect-fields input").setValue("2");
      expect(wrapper.find("fieldset fieldset").exists()).toBe(false);
      const groups = wrapper.findAll("fieldset");
      expect(groups[0].text()).not.toContain("必杀图标");
      expect(groups[1].text()).toContain("兜割");
    } else {
      await chooseResource(wrapper.get(".effect-fields .resource-picker"), "2");
    }
    await wrapper.findAll(".atlas-choice")[1].trigger("click");
    await flushPromises();
    expect(name().element.value).toBe("Edited");
    await vi.advanceTimersByTimeAsync(5000);
    await flushPromises();
    expect(admin.post.mock.calls[0][0]).toBe(`/admin/api/${kind}s`);
    expect(admin.post.mock.calls[1][0]).toBe("/admin/api/" + kind + "-effect");
    expect(admin.post.mock.calls[1][1]).toMatchObject({id: 1, kind, expected: "e1"});
    expect(name().element).toBe(nameField);
    expect(name().element.value).toBe("Name 2");
    expect(detail.scrollTop).toBe(115);
    expect(kind === "special" ? wrapper.get(".effect-fields input").element.value : wrapper.get(".effect-fields .resource-trigger").attributes("data-value")).toBe("1");
    await wrapper.get('[aria-label="页码"]').setValue("3");
    await wrapper.get("form.page-jump").trigger("submit");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(3);
    expect(name().element.value).toBe("Name 21");
    await applyFilters(wrapper, {search: kind === "special" ? "kabutowari" : "Edited"});
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);
    expect(name().element.value).toBe("Edited");
    expect(kind === "special" ? wrapper.get(".effect-fields input").element.value : wrapper.get(".effect-fields .resource-trigger").attributes("data-value")).toBe("2");
    vi.stubGlobal("confirm", vi.fn(() => true));
    await wrapper.get(".btn-outline-danger").trigger("click");
    await flushPromises();
    expect(admin.post).toHaveBeenLastCalledWith(`/admin/api/${kind}-delete`, {kind, id: 1, expected: "updated"});
    wrapper.unmount();
  });
}

it("keeps the current skill visible on conflict until retry succeeds", async () => {
  vi.useFakeTimers();
  const {wrapper, admin} = atlas();
  await flushPromises();
  admin.post.mockRejectedValueOnce(new Error("conflict"));
  await chooseResource(wrapper.get(".effect-fields .resource-picker"), "2");
  await wrapper.findAll("button").find(b => b.text() === "下一页").trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(wrapper.get(".effect-fields .resource-trigger").attributes("data-value")).toBe("2");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 3 页");
  wrapper.unmount();
});

it("shows actual skill names, ignores example aliases and links to the assigned effect", async () => {
  const {wrapper, admin} = atlas("skill", false, 21);
  await flushPromises();
  expect(wrapper.get('[aria-label="技能详情"] h2').text()).toBe("Name 21");
  expect(wrapper.text()).not.toMatch(/资料例名|炎の休息|网络值/);
  await wrapper.get('[aria-label="技能详情"] .btn-outline-secondary').trigger("click");
  await flushPromises();
  expect(wrapper.emitted("open")).toEqual([["skillEffects", 0]]);
  await applyFilters(wrapper, {search: "炎の休息"});
  await flushPromises();
  expect(wrapper.findAll("tbody tr")).toHaveLength(0);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});

it("groups concrete skills by type, includes unused types and only edits type metadata", async () => {
  vi.useFakeTimers();
  const {wrapper, admin} = atlas("skill", true, 0);
  await flushPromises();
  expect(wrapper.findAll("tbody tr")).toHaveLength(2);
  expect(wrapper.find(".effect-fields").exists()).toBe(false);
  expect(wrapper.text()).not.toMatch(/资料例名|删除|补齐/);
  expect(wrapper.findAll('[aria-label="技能效果详情"] .btn-outline-primary')).toHaveLength(23);
  await wrapper.get(".record-text input").setValue("Attack");
  await wrapper.findAll(".atlas-choice")[1].trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/skill-type", {
    id: 0, kind: "skillType", name: "Attack", description: "Rule 0", expected: {name: "強化", description: "Rule 0"},
  });
  expect(wrapper.text()).toContain("暂无关联技能");
  wrapper.unmount();
});

it("creates a separate level from the selected version", async () => {
  const {wrapper, admin} = atlas();
  vi.stubGlobal("prompt", () => "3");
  await flushPromises();
  admin.post.mockResolvedValueOnce({id: 21});
  await wrapper.findAll("button").find(button => button.text() === "新增等级").trigger("click");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/skill-level", {source_id: 1, level: 3, expected: "r0"});
  expect(wrapper.get(".record-text input").element.value).toBe("Name 21");
  wrapper.unmount();
});

it("saves and follows links across cached catalogs using references, even on another page", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  let name = "炎の休息LV2";
  admin.request = vi.fn(async () => ({
    skill_types: skillTypes(127),
    records: [{kind: "skill", id: 51, name, description: "説明", revision: "a", param: {em_cnattypeid: 15}}],
    effects: Array.from({length: 12}, (_, i) => ({
      kind: "skill", id: i + 1, references: i === 11 ? [51] : [], revision: "e", values: {em_cnattypeid: "15"},
    })),
  }));
  admin.post = vi.fn(async (_, body) => { name = body.name; return {revision: "b"}; });
  const wrapper = mount({
    components: {Skills},
    data: () => ({view: "skills", focus: undefined}),
    methods: {
      navigate(id, focus) {
        admin.navigate(() => { this.view = id; this.focus = focus; });
      },
    },
    template: `<KeepAlive><Skills :key="view" :effects-only="view === 'skillEffects'" :focus="focus"
      @open="navigate" /></KeepAlive>`,
  }, {global: {provide: {admin}}});
  await flushPromises();
  await applyFilters(wrapper, {search: "炎の休息"});
  await flushPromises();
  await wrapper.get(".record-text input[type=number]").setValue("3");
  const link = wrapper.get('[aria-label="技能详情"] .btn-outline-secondary');
  expect(link.text()).toContain("#14");
  await link.trigger("click");
  await flushPromises();
  expect(wrapper.find(".record-text").exists()).toBe(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 13 页");
  const back = wrapper.get('[aria-label="技能效果详情"] .btn-outline-primary');
  expect(back.text()).toContain("#51");
  expect(back.text()).toContain("炎の休息LV3");
  await back.trigger("click");
  await flushPromises();
  expect(wrapper.get(".record-text input").element.value).toBe("炎の休息LV3");
  expect(admin.request).toHaveBeenCalledTimes(3);
  wrapper.unmount();
});
