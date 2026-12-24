import { ref } from "vue";
import { AutosaveQueue } from "./autosave.js";

import { createClient } from "./http.js";

export function integer(value, minimum, maximum, label) {
  if (!/^-?\d+$/.test(String(value))) throw new Error(`${label}必须是整数`);
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < minimum || number > maximum) throw new Error(`${label}超出范围`);
  return number;
}
export const unsigned = (value, label) => integer(value, 0, 2147483647, label);
export const signed = (value, label) => integer(value, -2147483648, 2147483647, label);

export function createAdmin(schedule) {
  const {request, post, watchVersions} = createClient();
  const status = ref(""), definitionBusy = ref(false);
  const unsavedPrompt = ref("");
  let nextNavigation = null;
  const canSave = ref(false);
  const queue = new AutosaveQueue(message => {
    status.value = message;
    canSave.value = queue.pending() && !queue.busy;
  }, () => {
    if (canSave.value) status.value = "";
    canSave.value = false;
    if (nextNavigation) {
      const action = nextNavigation;
      nextNavigation = null;
      Promise.resolve().then(action).catch(error => { status.value = error.message; });
    }
  }, schedule);
  function navigate(action) {
    if (definitionBusy.value) { status.value = "定义操作进行中，请等待结果后切换"; return; }
    if (unsavedPrompt.value && !confirm(unsavedPrompt.value)) return;
    if (queue.pending()) {
      nextNavigation = action;
      status.value = "保存后切换";
      return;
    }
    Promise.resolve().then(action).catch(error => { status.value = error.message; });
  }
  function beforeUnload(event) {
    if (unsavedPrompt.value || queue.pending() || definitionBusy.value) {
      event.preventDefault();
      event.returnValue = "";
    }
  }
  return {queue, canSave, status, unsavedPrompt, navigate, definitionBusy, beforeUnload, request, post, watchVersions};
}
