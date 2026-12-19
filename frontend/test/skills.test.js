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

function atlas(kind = "skill") {
  const special = kind === "special";
  const field = special ? "em_geo" : "em_cnattypeid";
  const records = Array.from({length: 23}, (_, i) => ({
    id: i + 1, kind, name: "Name " + (i + 1), description: "Text",
    revision: "r" + i, param: {[field]: 1},
  }));
  const effects = records.map(({id}) => ({id, kind, revision: "e" + id, values: {[field]: "1"}}));
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({records, effects, skill_names: ["強化", "軽減"],
    special_rules: [{name: "一閃", symbol: "ISSEN", rate: 1, shape: ["####"]},
      {name: "兜割", symbol: "KABUTOWARI", rate: 1, shape: ["#", "#", "#", "#"]}]}));
  admin.post = vi.fn(async (_, body) => body.changes
    ? {values: body.changes, revision: "new", skill_revisions: {[body.id]: "updated"}} : {revision: "saved"});
  const wrapper = mount(Skills, {props: {kind}, global: {provide: {admin}}});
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
    const name = () => wrapper.get("input[maxlength='100']");
    await name().setValue("Edited");
    await wrapper.get(".effect-fields input").setValue("2");
    if (kind === "special") expect(wrapper.get("fieldset").text()).toContain("兜割");
    await wrapper.findAll(".atlas-choice")[1].trigger("click");
    await flushPromises();
    expect(name().element.value).toBe("Edited");
    await vi.advanceTimersByTimeAsync(5000);
    await flushPromises();
    expect(admin.post.mock.calls[0][0]).toBe(`/admin/api/${kind}s`);
    expect(admin.post.mock.calls[1][0]).toBe(`/admin/api/${kind}-effect`);
    expect(admin.post.mock.calls[1][1]).toMatchObject({id: 1, kind, expected: "e1"});
    expect(name().element.value).toBe("Name 2");
    expect(wrapper.get(".effect-fields input").element.value).toBe("1");
    await wrapper.get('[aria-label="页码"]').setValue("3");
    await wrapper.get("form.page-jump").trigger("submit");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(3);
    expect(name().element.value).toBe("Name 21");
    await wrapper.get('input[type="search"]').setValue(kind === "special" ? "kabutowari" : "Edited");
    await flushPromises();
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);
    expect(name().element.value).toBe("Edited");
    expect(wrapper.get(".effect-fields input").element.value).toBe("2");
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
