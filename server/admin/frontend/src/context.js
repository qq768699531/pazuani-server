import { ref } from "vue";
import { AutosaveQueue } from "./autosave.js";

export async function request(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}
export function post(path, payload) {
  return request(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
}
export function integer(value, minimum, maximum, label) {
  if (!/^-?\d+$/.test(String(value))) throw new Error(`${label}必须是整数`);
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < minimum || number > maximum) throw new Error(`${label}超出范围`);
  return number;
}
export const unsigned = (value, label) => integer(value, 0, 2147483647, label);
export const signed = (value, label) => integer(value, -2147483648, 2147483647, label);

export function discardAndReload(admin, keys, action) {
  const pending = keys.filter(key => admin.queue.entries.has(key));
  if (pending.some(key => admin.queue.entries.get(key).inFlight)) {
    admin.status.value = "本项正在保存，请等待请求结束后重读";
    return;
  }
  if (pending.length && !confirm("确认放弃本域未保存的修改并重新读取？其他领域的修改仍会保留。")) return;
  admin.navigate(action);
  pending.forEach(key => admin.queue.discard(key));
}

export function createAdmin(schedule) {
  const status = ref(""), mailSending = ref(false), pendingMail = ref(null), definitionBusy = ref(false);
  let nextNavigation = null;
  const queue = new AutosaveQueue(message => { status.value = message; }, () => {
    if (nextNavigation) {
      const action = nextNavigation;
      nextNavigation = null;
      Promise.resolve().then(action).catch(error => { status.value = error.message; });
    }
  }, schedule);
  function navigate(action) {
    if (mailSending.value) { status.value = "邮件投递中，请等待结果后切换"; return; }
    if (definitionBusy.value) { status.value = "定义操作进行中，请等待结果后切换"; return; }
    if (queue.pending()) {
      nextNavigation = action;
      status.value = "有未保存的修改，自动保存成功后切换；失败时请先解决错误";
      return;
    }
    Promise.resolve().then(action).catch(error => { status.value = error.message; });
  }
  function beforeUnload(event) {
    if (queue.pending() || mailSending.value || pendingMail.value || definitionBusy.value) {
      event.preventDefault();
      event.returnValue = "";
    }
  }
  return {queue, status, navigate, mailSending, pendingMail, definitionBusy, beforeUnload, request, post};
}
