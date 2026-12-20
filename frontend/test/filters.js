import { DOMWrapper, flushPromises } from "@vue/test-utils";

// jsdom does not implement native modal dialogs.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
}

export async function filterDialog(wrapper) {
  await wrapper.get(`header [aria-haspopup="dialog"]`).trigger("click");
  await flushPromises();
  return new DOMWrapper(document.querySelector("dialog.atlas-filters[open]"));
}

export async function applyFilters(wrapper, values) {
  const dialog = await filterDialog(wrapper);
  for (const [name, value] of Object.entries(values)) {
    const option = dialog.find(`button[name="${name}"][value="${value}"]`);
    if (option.exists()) await option.trigger("click");
    else await dialog.get(`[name="${name}"]`).setValue(value);
  }
  await dialog.get("form").trigger("submit");
  await flushPromises();
}

export async function chooseResource(picker, value) {
  await picker.get(".resource-trigger").trigger("click");
  await flushPromises();
  await picker.get(`[data-choice="${value}"]`).trigger("click");
  await flushPromises();
}
