import { mount, flushPromises } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import PreviewImage from "../src/characters/PreviewImage.vue";
import AttributeIcon from "../src/characters/AttributeIcon.vue";
import SkillEffect from "../src/skills/SkillEffect.vue";

test("only requests verified special type icons", async () => {
  const wrapper = mount(SkillEffect, {
    props: { rules: Array.from({length: 20}, () => ({name: "一閃", shape: ["####"], rate: 1})),
      effect: { kind: "special", id: 3, values: { em_geo: "20" } } },
    global: { provide: { admin: {} } },
  });
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/special-types/19/icon?attribute=0");
  for (const effect of [{ kind: "special", values: { em_geo: 100 } }, { kind: "skill", values: { em_geo: 1 } }]) {
    await wrapper.setProps({ effect });
    expect(wrapper.find("img").exists()).toBe(false);
  }
});

afterEach(() => vi.unstubAllGlobals());

test("shows a safe actionable reason for a failed image", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: false, json: async () => ({ reason_code: "metadata_missing", error: "secret" }),
  }));
  const wrapper = mount(PreviewImage, { props: { src: "/admin/api/characters/1/portrait", alt: "portrait" } });
  await wrapper.get("img").trigger("error");
  await flushPromises();
  expect(wrapper.text()).toContain("runtime/preview-global-metadata.dat");
  expect(wrapper.text()).not.toContain("secret");
  await wrapper.setProps({ src: "/admin/api/characters/1/avatar" });
  expect(wrapper.find("img").exists()).toBe(true);
});

test("shows the fixed special icon atlas location when missing", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: false, json: async () => ({ reason_code: "atlas_missing" }),
  }));
  const wrapper = mount(PreviewImage, { props: { src: "/admin/api/special-types/0/icon?attribute=0", alt: "special" } });
  await wrapper.get("img").trigger("error");
  await flushPromises();
  expect(wrapper.text()).toContain("runtime/resource/GameObject/UI_common_2.prefab");
  expect(wrapper.text()).toContain("runtime/resource/Texture2D/UI_common_2.png");
  expect(wrapper.text()).not.toContain("preview-unity-assets-root.txt");
});

test("ignores an obsolete image error after the source changes", async () => {
  let finish;
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(resolve => { finish = resolve; })));
  const wrapper = mount(PreviewImage, { props: { src: "/old", alt: "portrait" } });
  await wrapper.get("img").trigger("error");
  await wrapper.setProps({ src: "/new" });
  finish({ ok: false, json: async () => ({ reason_code: "metadata_missing" }) });
  await flushPromises();
  expect(wrapper.get("img").attributes("src")).toBe("/new");
});

test("attribute icons keep accessible labels and report the missing atlas without fake icons", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: false, json: async () => ({ reason_code: "atlas_missing" }),
  }));
  const wrapper = mount(AttributeIcon, { props: { attribute: 2 } });
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/attribute-icons/2");
  expect(wrapper.get("img").attributes("alt")).toBe("属性 STORM");
  expect(wrapper.get("img").attributes("title")).toBe("属性 STORM");
  await wrapper.get("img").trigger("error");
  await flushPromises();
  expect(wrapper.text()).toContain("缺图");
  expect(wrapper.get(".preview-fallback").attributes("title"))
    .toContain("runtime/resource/GameObject/UI_common_2.prefab");
  expect(wrapper.get(".preview-fallback").attributes("aria-label")).toContain("属性 STORM");
  const unknown = mount(AttributeIcon, { props: { attribute: 7 } });
  expect(unknown.find("img").exists()).toBe(false);
  expect(unknown.text()).toContain("未知属性 7");
});
