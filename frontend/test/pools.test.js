import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import PoolEditor from "../src/players/PoolEditor.vue";

it("uses one settings fieldset and disables it while loading plans", async () => {
  let finish;
  const plans = new Promise(resolve => { finish = resolve; });
  const admin = {queue: {entries: new Map()}, request: async path => path.includes("gacha-config")
    ? {server_time: 100, revision: "a", values: {enabled: false, title: "Pool", description: "Test"}}
    : plans};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.text()).not.toContain("重新读取");
  expect(wrapper.text()).not.toContain("客户端类型与测试兼容说明");
  expect(wrapper.findAll("fieldset")).toHaveLength(1);
  expect(wrapper.get("fieldset").element.disabled).toBe(true);
  finish({pools: [], revision: 0, active: null, characters: []});
  await flushPromises();
  expect(wrapper.get("fieldset").element.disabled).toBe(false);
  wrapper.unmount();
});

it("edits a weighted pool separately from the active selection and publishes explicitly", async () => {
  const admin = {request: async () => ({pools: [], revision: 2, active: null,
    characters: [{id: 7, name: "A", star: 1}, {id: 9, name: "B", star: 2}]}),
    status: {}, post: vi.fn(async (_, data) => ({...data, revision: 3}))};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}, stubs: {GachaConfig: true}}});
  await flushPromises();
  const click = text => wrapper.findAll("button").find(b => b.text().includes(text)).trigger("click");
  expect(wrapper.text()).toContain("不选用方案（关闭卡池）");
  await click("新建方案");
  await wrapper.get("input[maxlength]").setValue("Demo");
  await click("添加全部匹配项");
  await wrapper.get('input[type="number"]').setValue("3");
  expect(wrapper.text()).toContain("75.0000%");
  expect(admin.post).not.toHaveBeenCalled();
  await wrapper.get("select").setValue("0");
  await click("保存全部方案");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-pools", {active: "Demo", expected: 2,
    pools: [{name: "Demo", entries: [{id: 7, weight: 3}, {id: 9, weight: 1}]}]});
  expect(wrapper.text()).toContain("当前选用 · Demo");
  wrapper.unmount();
});

it("keeps separate drafts, lists and save targets for each draw type", async () => {
  const admin = {navigate: action => action(), request: vi.fn(async () => ({pools: [], revision: 0, active: null,
    characters: Array.from({length: 6}, (_, i) => ({id: i + 1, name: "A", star: 2}))})),
    status: {}, post: vi.fn(async (_, data) => ({...data, revision: 1}))};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}, stubs: {GachaConfig: true}}});
  await flushPromises();
  async function click(text) {
    await wrapper.findAll("button").find(b => b.text().includes(text)).trigger("click");
    await flushPromises();
  }
  await click("新建方案");
  await wrapper.get("input[maxlength]").setValue("好友草稿");
  await click("活动箱卡池");
  expect(admin.request).toHaveBeenLastCalledWith("/admin/api/gacha-pools?kind=box");
  await click("新建方案");
  await wrapper.get("input[maxlength]").setValue("活动");
  await click("添加全部匹配项");
  expect(wrapper.find('input[type="number"]').exists()).toBe(false);
  await click("保存全部方案");
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-pools", expect.objectContaining({kind: "box"}));
  await click("阶梯卡池");
  await click("新建方案");
  expect(wrapper.findAll("button").find(b => b.text() === "添加全部匹配项").element.disabled).toBe(true);
  for (const [name, kind] of [["稀有十连", "rare_10"], ["阶梯三", "stepup3"], ["限定好友", "limited_friend"]]) {
    await click(name);
    expect(admin.request).toHaveBeenLastCalledWith("/admin/api/gacha-pools?kind=" + kind);
  }
  await click("好友卡池");
  expect(wrapper.get("input[maxlength]").element.value).toBe("好友草稿");
  wrapper.unmount();
});

it("removes the correct member on page two and returns to the last remaining page", async () => {
  const characters = Array.from({length: 51}, (_, i) => ({id: i+1, name: "A", star: 2}));
  const admin = {navigate: action => action(), request: async () => ({revision: 0, active: null, characters,
    pools: [{name: "A", entries: characters.map(({id}) => ({id, weight: 1}))}]})};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}, stubs: {GachaConfig: true}}});
  await flushPromises();
  await wrapper.get("#friend-members-page-input").setValue("2");
  await wrapper.get('[aria-label="方案成员列表分页"] form.page-jump').trigger("submit");
  await flushPromises();
  expect(wrapper.get("fieldset tbody tr").text()).toContain("#51");
  await wrapper.get("fieldset tbody button").trigger("click");
  await flushPromises();
  expect(wrapper.findAll("fieldset tbody tr")).toHaveLength(50);
  expect(wrapper.get("fieldset tbody tr").text()).toContain("#1");
  expect(wrapper.find("#friend-members-page-input").exists()).toBe(false);
  wrapper.unmount();
});
