import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import PoolEditor from "../src/players/PoolEditor.vue";

it("saves the Boss price and raw stock independently of the weighted roster", async () => {
  const admin = createAdmin();
  const values = {title: "首领", enabled: false, price: null, stock: null, description: "首领召唤"};
  admin.request = async path => {
    if (path === "/admin/api/gacha-kinds") return {server_time: 100, kinds: [{kind: "boss", title: "首领"}]};
    if (path.includes("gacha-config")) return {values, server_time: 100, revision: "a"};
    return {entries: [], characters: [], revision: 1};
  };
  admin.post = vi.fn(async (_, body) => ({values: {...values, ...body.changes}, server_time: 100, revision: "b"}));
  const wrapper = mount(PoolEditor, {global: {provide: {admin}}});
  try {
    await flushPromises();
    expect(wrapper.text()).toContain("权重");
    const fields = wrapper.findAll('fieldset input[type="number"]');
    expect(fields).toHaveLength(2);
    await fields[0].setValue("0");
    await fields[1].setValue("31");
    await admin.queue.tick();
    await flushPromises();
    expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-config", {
      kind: "boss", changes: {price: 0, stock: 31}, expected: "a",
    });
  } finally {
    wrapper.unmount();
  }
});

it("confirms a shared panel switch and leaves navigation free after a rejected save", async () => {
  vi.useFakeTimers();
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
  vi.stubGlobal("confirm", confirm);
  const admin = createAdmin();
  const values = {title: "强敌幻玉", enabled: false, description: "Test"};
  admin.request = async path => {
    if (path === "/admin/api/gacha-kinds") return {server_time: 100, kinds: [
      {kind: "tough_medal", title: "强敌幻玉", enabled: false},
      {kind: "medal", title: "幻玉", enabled: true},
    ]};
    if (path.includes("gacha-config")) return {values, server_time: 100, revision: "a",
      conflicts: {medal: "幻玉"}, switch_token: "token"};
    return {entries: [], characters: [], revision: 1};
  };
  admin.post = vi.fn().mockRejectedValueOnce(new Error("请重新确认")).mockResolvedValue({
    values: {...values, enabled: true}, server_time: 101, closed: ["medal"], revision: "b",
  });
  const wrapper = mount(PoolEditor, {global: {provide: {admin}}});
  try {
    await flushPromises();
    const toggle = wrapper.get('[aria-label="启用卡池"]');
    await toggle.trigger("click");
    await flushPromises();
    expect(confirm.mock.calls[0][0]).toContain("幻玉 (medal)");
    expect(admin.post).not.toHaveBeenCalled();
    await toggle.trigger("click");
    await vi.advanceTimersByTimeAsync(15000);
    expect(wrapper.text()).toContain("请重新确认");
    expect(admin.post).toHaveBeenCalledTimes(1);
    expect(admin.queue.pending()).toBe(false);
    expect(admin.definitionBusy.value).toBe(false);
    await toggle.trigger("click");
    await flushPromises();
    expect(admin.post).toHaveBeenLastCalledWith("/admin/api/gacha-config", {
      kind: "tough_medal", changes: {enabled: true, switch_token: "token"}, expected: "a",
    });
    expect(wrapper.findAll("tbody tr td:last-child").map(cell => cell.text())).toEqual(["已启用", "已关闭"]);
  } finally {
    wrapper.unmount();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});

function withKinds(admin) {
  const request = admin.request;
  admin.request = vi.fn(path => path === "/admin/api/gacha-kinds"
    ? {server_time: 100, kinds: ["friend", "box", "stepup", "rare", "rare_10", "stepup3", "limited_friend", "medal", "tough_medal"]
      .map(kind => ({kind, title: kind}))} : request(path));
  return admin;
}

it("places the switch beside Save and shows confirmed states for all pools", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  const values = {title: "好友", enabled: false, daily_free: 1, description: "Test"};
  admin.request = async path => {
    if (path === "/admin/api/gacha-kinds") return {server_time: 100, kinds: [
      {kind: "friend", title: "好友", enabled: false},
      {kind: "gold", title: "金券", enabled: true, ends_at: 102},
    ]};
    if (path.includes("gacha-config")) return {values, material: "友情点", cost: "友情点 ×100", server_time: 100, revision: "a"};
    return {entries: [], characters: [], revision: 1};
  };
  admin.post = vi.fn(async (_, body) => ({values: {...values, ...body.changes}, server_time: 105, revision: "b"}));
  const wrapper = mount(PoolEditor, {global: {provide: {admin}}});
  try {
    await flushPromises();
    const list = wrapper.get('[aria-label="卡池列表"]');
    expect(list.findAll("thead th").map(cell => cell.text())).toEqual(["UID", "名称", "消耗", "方式", "状态"]);
    expect(list.get("tbody td:nth-child(3)").text()).toBe("友情点 ×100");
    const states = () => list.findAll("tbody tr td:last-child").map(cell => cell.get('[role="img"]').attributes("aria-label"));
    expect(states()).toEqual(["已关闭", "已启用"]);
    const actions = wrapper.get('[aria-label="卡池详情"] .atlas-actions');
    expect(actions.findAll("button").map(b => b.text())).toEqual(["启用卡池", "保存名单"]);
    await actions.get("button").trigger("click");
    await vi.advanceTimersByTimeAsync(5000);
    expect(states()).toEqual(["已启用", "已关闭"]);
    expect(actions.get("button").text()).toBe("关闭卡池");
  } finally {
    wrapper.unmount();
    vi.useRealTimers();
  }
});

it("uses one settings fieldset and disables it while loading roster", async () => {
  let finish;
  const roster = new Promise(resolve => { finish = resolve; });
  const admin = {queue: {entries: new Map()}, request: async path => path.includes("gacha-config")
    ? {server_time: 100, revision: "a", values: {enabled: false, title: "Pool", description: "Test"}}
    : roster};
  const wrapper = mount(PoolEditor, {global: {provide: {admin: withKinds(admin)}}});
  await flushPromises();
  expect(wrapper.text()).not.toContain("重新读取");
  expect(wrapper.text()).not.toContain("客户端类型与规则说明");
  expect(wrapper.findAll("fieldset")).toHaveLength(1);
  expect(wrapper.get("fieldset").element.disabled).toBe(true);
  finish({entries: [], revision: 0, characters: []});
  await flushPromises();
  expect(wrapper.get("fieldset").element.disabled).toBe(false);
  wrapper.unmount();
});

it("edits members and weights, preserving the draft on conflict", async () => {
  const admin = {request: async () => ({entries: [{id: 7, weight: 1}], revision: 2,
    characters: [{id: 7, name: "A", star: 1}, {id: 9, name: "B", star: 2}]}),
    status: {}, post: vi.fn(async (_, data) => ({...data, revision: 3}))
      .mockRejectedValueOnce(new Error("版本冲突"))};
  const wrapper = mount(PoolEditor, {global: {provide: {admin: withKinds(admin)}, stubs: {GachaConfig: true}}});
  await flushPromises();
  const click = text => wrapper.findAll("button").find(b => b.text().includes(text)).trigger("click");
  expect(wrapper.text()).not.toContain("方案");
  await wrapper.get('[aria-label="搜索可添加武将"]').setValue("B");
  await wrapper.get('[aria-label="待添加武将"]').setValue("9");
  await click("添加成员");
  expect(wrapper.findAll("select option")).toHaveLength(1);
  await wrapper.get('[aria-label="权重 7"]').setValue("3");
  expect(wrapper.text()).toContain("75.0000%");
  expect(admin.post).not.toHaveBeenCalled();
  await click("保存名单");
  await flushPromises();
  expect(wrapper.text()).toContain("版本冲突");
  expect(wrapper.text()).toContain("75.0000%");
  await click("保存名单");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-pools", {kind: "friend", revision: 2,
    entries: [{id: 7, weight: 3}, {id: 9, weight: 1}]});
  expect(wrapper.text()).not.toContain("未保存");
  wrapper.unmount();
});

it("keeps separate drafts, lists and save targets for each draw type", async () => {
  const admin = {navigate: action => action(), request: vi.fn(async () => ({entries: [{id: 1, weight: 1}], revision: 0,
    characters: Array.from({length: 6}, (_, i) => ({id: i + 1, name: "A", star: 2}))})),
    status: {}, post: vi.fn(async (_, data) => ({...data, revision: 1}))};
  const wrapper = mount(PoolEditor, {global: {provide: {admin: withKinds(admin)}, stubs: {GachaConfig: true}}});
  await flushPromises();
  async function click(text) {
    await wrapper.findAll("button").find(b => b.text().includes(text)).trigger("click");
    await flushPromises();
  }
  await wrapper.get('[aria-label="权重 1"]').setValue("8");
  await click("活动箱卡池");
  expect(admin.request).toHaveBeenLastCalledWith("/admin/api/gacha-pools?kind=box");
  await click("移除");
  expect(wrapper.find('input[type="number"]').exists()).toBe(false);
  await click("保存名单");
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-pools", {kind: "box", entries: [], revision: 0});
  for (const kind of ["medal", "tough_medal"]) {
    await click(kind + " ·");
    expect(admin.request).toHaveBeenLastCalledWith("/admin/api/gacha-pools?kind=" + kind);
    expect(wrapper.get('[aria-label="权重 1"]').element.value).toBe("1");
  }
  await click("stepup ·");
  for (const [name, kind] of [["普通常驻十连", "rare_10"], ["stepup3", "stepup3"], ["限定好友", "limited_friend"]]) {
    await click(name);
    expect(admin.request).toHaveBeenLastCalledWith("/admin/api/gacha-pools?kind=" + kind);
  }
  await click("普通常驻单抽卡池");
  await wrapper.get('[aria-label="权重 1"]').setValue("5");
  await click("普通常驻十连");
  expect(wrapper.text()).toContain("共用名单");
  expect(wrapper.get('[aria-label="权重 1"]').element.value).toBe("5");
  await click("好友卡池");
  expect(wrapper.get('[aria-label="权重 1"]').element.value).toBe("8");
  wrapper.unmount();
});

it("returns to page one after removing the last member on page two", async () => {
  const characters = Array.from({length: 51}, (_, i) => ({id: i+1, name: "A", star: 2}));
  const admin = {navigate: action => action(), request: async () => ({revision: 0, characters,
    entries: characters.map(({id}) => ({id, weight: 1}))})};
  const wrapper = mount(PoolEditor, {global: {provide: {admin: withKinds(admin)}, stubs: {GachaConfig: true}}});
  await flushPromises();
  await wrapper.get("#friend-members-page-input").setValue("2");
  await wrapper.get('[aria-label="卡池成员列表分页"] form.page-jump').trigger("submit");
  await flushPromises();
  expect(wrapper.get("fieldset tbody tr").text()).toContain("#51");
  await wrapper.get('[aria-label="移除 51"]').trigger("click");
  await flushPromises();
  expect(wrapper.get("fieldset tbody tr").text()).toContain("#1");
  expect(wrapper.find("#friend-members-page-input").exists()).toBe(false);
  wrapper.unmount();
});

it("creates and deletes an independent special pool, then restores a missing fixed pool", async () => {
  let kinds = [];
  const admin = {navigate: fn => fn(), request: async path => path.endsWith("gacha-kinds")
    ? {kinds: [...kinds]} : {revision: 0, characters: [], entries: []},
    post: vi.fn(async (_, data) => {
      if (data.delete) { kinds = []; return {deleted: data.delete}; }
      const item = {kind: data.kind === "stepup" ? "stepup4" : data.kind, title: data.title};
      kinds.push(item);
      return item;
    })};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}, stubs: {GachaConfig: true}}});
  await flushPromises();
  async function click(text) {
    await wrapper.findAll("button").find(b => b.text() === text).trigger("click");
    await flushPromises();
  }
  async function create(kind) {
    await click("新增卡池");
    await wrapper.get('[aria-label="新卡池类型"]').setValue(kind);
    await wrapper.get('[aria-label="新卡池名称"]').setValue("春祭");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(admin.post).toHaveBeenLastCalledWith("/admin/api/gacha-kinds", {kind, title: "春祭"});
  }
  const actions = wrapper.get('[aria-label="卡池管理操作"]');
  expect(actions.findAll("button").map(b => b.text())).toEqual(["新增卡池", "删除卡池"]);
  expect(actions.findAll("button")[1].element.disabled).toBe(true);
  await create("stepup");
  expect(wrapper.get('[aria-label="卡池详情"]').text()).toContain("春祭 · 特赏卡池");
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  await click("删除卡池");
  expect(admin.post).toHaveBeenCalledTimes(1);
  await click("删除卡池");
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/gacha-kinds", {delete: "stepup4"});
  expect(wrapper.text()).toContain("暂无卡池");
  await create("friend");
  expect(wrapper.text()).toContain("春祭 · 好友卡池");
  confirm.mockRestore();
  wrapper.unmount();
});
