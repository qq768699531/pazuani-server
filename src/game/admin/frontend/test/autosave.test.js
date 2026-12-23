import { afterEach, describe, expect, it, vi } from "vitest";
import { AutosaveQueue } from "../src/autosave.js";
import { createAdmin } from "../src/context.js";

afterEach(() => vi.useRealTimers());

describe("global autosave", () => {
  it("uses one five-second timer, retries failures, and preserves edits during a slow request", async () => {
    vi.useFakeTimers();
    let release, calls = 0, message;
    const queue = new AutosaveQueue(text => { message = text; }, () => {});
    await vi.advanceTimersByTimeAsync(5000);
    expect(calls).toBe(0);
    const save = vi.fn(async (_base, _next, token) => {
      calls++;
      if (calls === 1) throw new Error("offline");
      if (calls === 2) await new Promise(resolve => { release = resolve; });
      return token + 1;
    });
    queue.stage("a", {name: "old"}, {name: "first"}, 1, save);
    await vi.advanceTimersByTimeAsync(5000);
    expect(message).toContain("保存失败");
    expect(queue.pending()).toBe(true);
    await vi.advanceTimersByTimeAsync(5000);
    expect(calls).toBe(2);
    queue.stage("a", {name: "old"}, {name: "second"}, 1, save);
    await vi.advanceTimersByTimeAsync(5000);
    expect(calls).toBe(2);
    release();
    await vi.waitFor(() => expect(queue.busy).toBe(false));
    await vi.advanceTimersByTimeAsync(5000);
    expect(calls).toBe(3);
    expect(save.mock.calls[2]).toEqual([{name: "first"}, {name: "second"}, 2]);
    expect(queue.pending()).toBe(false);
  });

  it("keeps conflicting edits and postpones navigation until successful save", async () => {
    let interval, navigate = vi.fn(), conflict = true;
    const admin = createAdmin(callback => { interval = callback; });
    const save = vi.fn(async () => { if (conflict) throw new Error("changed since loaded"); return 2; });
    admin.queue.stage("a", {value: 1}, {value: 2}, 1, save);
    admin.navigate(navigate);
    const event = {preventDefault: vi.fn(), returnValue: undefined};
    admin.beforeUnload(event);
    expect(event.preventDefault).toHaveBeenCalledOnce();
    interval();
    await vi.waitFor(() => expect(admin.status.value).toContain("changed since loaded"));
    expect(navigate).not.toHaveBeenCalled();
    expect(admin.queue.pending()).toBe(true);
    conflict = false;
    interval();
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledOnce());
    expect(admin.queue.pending()).toBe(false);
  });

  it("blocks navigation and warns on unload while a definition operation is in flight", () => {
    const admin = createAdmin(() => {}), navigate = vi.fn();
    admin.definitionBusy.value = true;
    admin.navigate(navigate);
    const event = {preventDefault: vi.fn(), returnValue: undefined};
    admin.beforeUnload(event);
    expect(navigate).not.toHaveBeenCalled();
    expect(event.preventDefault).toHaveBeenCalledOnce();
  });
});
