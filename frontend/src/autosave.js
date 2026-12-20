export class AutosaveQueue {
  constructor(notify, idle, schedule = setInterval) {
    this.entries = new Map();
    this.busy = false;
    this.notify = notify;
    this.idle = idle;
    schedule(() => { void this.tick(); }, 5000);
  }
  static clone(value) { return JSON.parse(JSON.stringify(value)); }
  static equal(left, right) { return JSON.stringify(left) === JSON.stringify(right); }
  static commit(entry, snapshot, token) {
    const canonical = entry.committed?.(snapshot, token);
    if (canonical === undefined) return;
    for (const key of Object.keys(snapshot)) {
      if (AutosaveQueue.equal(entry.desired[key], snapshot[key]))
        entry.desired[key] = AutosaveQueue.clone(canonical[key]);
    }
    entry.base = AutosaveQueue.clone(canonical);
  }
  pending() { return this.busy || this.entries.size > 0; }
  stage(key, base, desired, token, save, committed) {
    let entry = this.entries.get(key);
    if (!entry) {
      entry = {base: AutosaveQueue.clone(base), token, save, committed, inFlight: false};
      this.entries.set(key, entry);
    }
    entry.desired = AutosaveQueue.clone(desired);
    if (!entry.inFlight && AutosaveQueue.equal(entry.base, entry.desired)) {
      this.entries.delete(key);
      if (!this.pending()) this.idle();
    } else this.notify("待保存");
  }
  async tick() {
    if (this.busy || !this.entries.size) return;
    this.busy = true;
    const batch = Array.from(this.entries, ([key, entry]) => ({
      key, entry, snapshot: AutosaveQueue.clone(entry.desired),
    }));
    this.notify("保存中");
    let error = null;
    for (const {key, entry, snapshot} of batch) {
      if (this.entries.get(key) !== entry) continue;
      entry.inFlight = true;
      try {
        const token = await entry.save(entry.base, snapshot, entry.token);
        entry.base = snapshot;
        entry.token = token;
        AutosaveQueue.commit(entry, snapshot, token);
        entry.inFlight = false;
        if (AutosaveQueue.equal(entry.base, entry.desired)) this.entries.delete(key);
      } catch (failure) {
        entry.inFlight = false;
        error = failure;
      }
    }
    this.busy = false;
    if (error) this.notify(`保存失败：${error.message}`);
    else if (this.entries.size) this.notify("待保存");
    else { this.notify("已保存"); this.idle(); }
  }
}
