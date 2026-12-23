import { expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import App from "../src/App.vue";
import CharacterBasicPanel from "../src/characters/CharacterBasicPanel.vue";

it("keeps star selection in character editing without a definition manager", () => {
  const app = mount(App, { global: { stubs: { Characters: true, Skills: true, Players: true } } });
  expect(app.find("main > nav").text()).not.toContain("星级定义");
  app.unmount();

  const stars = [0, 2, 3, 4, 5, 6, 7].map((star_id, i) => ({star_id, star_level: i + 1}));
  const panel = mount(CharacterBasicPanel, {
    props: { form: {star_id: 0}, data: {stars, skill_choices: []}, attributes: [] },
  });
  const select = panel.get(".star-options");
  expect(select.findAll("button").map(option => option.text())).toEqual(
    ["1星", "2星", "3星", "4星", "5星", "6星", "7星"]);
  expect(select.get("[aria-pressed=true]").text()).toBe("1星");
  panel.unmount();
});
