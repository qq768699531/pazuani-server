import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Skills from "../src/skills/Skills.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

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

function atlas(kind = "skill", effectsOnly = false, focus) {
  const special = kind === "special";
  const field = special ? "em_geo" : "em_cnattypeid";
  const records = Array.from({length: 23}, (_, i) => ({
    id: i + 1, kind, name: "Name " + (i + 1), description: "Text",
    revision: "r" + i, param: {[field]: 1},
  }));
  const effects = records.map(({id}) => ({id, kind, references: [id], revision: "e" + id, values: {[field]: "1"}}));
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({records, effects, skill_examples: {0: "炎の休息"}, skill_names: ["強化", "軽減"],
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
    expect(wrapper.findAll(".effect-fields")).toHaveLength(kind === "special" ? 1 : 0);
    const name = () => wrapper.get("input[maxlength='100']");
    await name().setValue("Edited");
    if (kind === "special") {
      await wrapper.get(".effect-fields input").setValue("2");
      expect(wrapper.get("fieldset").text()).toContain("兜割");
    }
    await wrapper.findAll(".atlas-choice")[1].trigger("click");
    await flushPromises();
    expect(name().element.value).toBe("Edited");
    await vi.advanceTimersByTimeAsync(5000);
    await flushPromises();
    expect(admin.post.mock.calls[0][0]).toBe(`/admin/api/${kind}s`);
    if (kind === "special") expect(admin.post.mock.calls[1][0]).toBe("/admin/api/special-effect");
    if (kind === "special") expect(admin.post.mock.calls[1][1]).toMatchObject({id: 1, kind, expected: "e1"});
    expect(name().element.value).toBe("Name 2");
    if (kind === "special") expect(wrapper.get(".effect-fields input").element.value).toBe("1");
    await wrapper.get('[aria-label="页码"]').setValue("3");
    await wrapper.get("form.page-jump").trigger("submit");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(3);
    expect(name().element.value).toBe("Name 21");
    await wrapper.get('input[type="search"]').setValue(kind === "special" ? "kabutowari" : "Edited");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);
    expect(name().element.value).toBe("Edited");
    if (kind === "special") expect(wrapper.get(".effect-fields input").element.value).toBe("2");
    vi.stubGlobal("confirm", vi.fn(() => true));
    await wrapper.get(".btn-outline-danger").trigger("click");
    await flushPromises();
    expect(admin.post).toHaveBeenLastCalledWith(`/admin/api/${kind}-delete`, {kind, id: 1, expected: kind === "special" ? "updated" : "saved"});
    wrapper.unmount();
  });
}

it("keeps the current skill visible on conflict until retry succeeds", async () => {
  vi.useFakeTimers();
  const {wrapper, admin} = atlas("skill", true);
  await flushPromises();
  admin.post.mockRejectedValueOnce(new Error("conflict"));
  await wrapper.get(".effect-fields input").setValue("2");
  await wrapper.findAll("button").find(b => b.text() === "下一页").trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(wrapper.get(".effect-fields input").element.value).toBe("2");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 3 页");
  wrapper.unmount();
});

it("shows actual skill names, ignores example aliases and links to the assigned effect", async () => {
  const {wrapper, admin} = atlas("skill", false, 21);
  await flushPromises();
  expect(wrapper.get('[aria-label="技能详情"] h2').text()).toBe("Name 21");
  expect(wrapper.text()).not.toMatch(/资料例名|炎の休息|強化|网络值/);
  await wrapper.get('[aria-label="技能详情"] .btn-outline-primary').trigger("click");
  expect(wrapper.emitted("open")).toEqual([["skillEffects", 21]]);
  await wrapper.get('input[type="search"]').setValue("炎の休息");
  await flushPromises();
  expect(wrapper.findAll("tbody tr")).toHaveLength(0);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});

it("edits effects independently and saves before following the skill link", async () => {
  vi.useFakeTimers();
  const {wrapper, admin} = atlas("skill", true, 22);
  await flushPromises();
  expect(wrapper.text()).toContain("技能效果图鉴");
  expect(wrapper.text()).not.toMatch(/资料例名|删除|补齐/);
  expect(wrapper.find(".record-text").exists()).toBe(false);
  expect(wrapper.text()).toContain("第 3 / 3 页");
  const target = wrapper.get('[aria-label="技能效果详情"] .btn-outline-primary');
  expect(target.text()).toContain("Name 22");
  await wrapper.get(".effect-fields input").setValue("2");
  await target.trigger("click");
  expect(wrapper.emitted("open")).toEqual([["skills", 22]]);
  const switchView = vi.fn();
  admin.navigate(switchView);
  expect(switchView).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/skill-effect",
    {id: 22, kind: "skill", changes: {em_cnattypeid: "2"}, expected: "e22"});
  expect(switchView).toHaveBeenCalledOnce();
  expect(wrapper.get('[aria-label="技能效果详情"] h2').text()).toBe("軽減");
  wrapper.unmount();
});

it("saves and follows links across cached catalogs using references, even on another page", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  let name = "炎の休息LV2";
  admin.request = vi.fn(async () => ({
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
  await wrapper.get("input[type=search]").setValue("炎の休息");
  await flushPromises();
  await wrapper.get(".record-text input").setValue("炎の休息LV3");
  const link = wrapper.get('[aria-label="技能详情"] .btn-outline-primary');
  expect(link.text()).toContain("#12");
  await link.trigger("click");
  await flushPromises();
  expect(wrapper.find(".record-text").exists()).toBe(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(wrapper.text()).toContain("第 2 / 2 页");
  const back = wrapper.get('[aria-label="技能效果详情"] .btn-outline-primary');
  expect(back.text()).toContain("#51 · 炎の休息LV3");
  await back.trigger("click");
  await flushPromises();
  expect(wrapper.get(".record-text input").element.value).toBe("炎の休息LV3");
  expect(admin.request).toHaveBeenCalledTimes(3);
  wrapper.unmount();
});
