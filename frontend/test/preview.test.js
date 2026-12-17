import { mount, flushPromises } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import PreviewImage from "../src/characters/PreviewImage.vue";
import SkillRecord from "../src/skills/SkillRecord.vue";

test("only requests verified special type icons", async () => {
  const wrapper = mount(SkillRecord, {
    props: { record: { kind: "special", id: 3, param: { em_geo: 20 } } },
    global: { provide: { admin: {} } },
  });
  expect(wrapper.get("img").attributes("src")).toBe("/admin/api/special-types/19/icon?attribute=0");
  for (const record of [{ kind: "special", param: { em_geo: 100 } }, { kind: "skill", param: { em_geo: 1 } }]) {
    await wrapper.setProps({ record });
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
