<script setup>
import { api } from "./api.js";
import { inject, onMounted, reactive, ref } from "vue";
import InstanceRecord from "./InstanceRecord.vue";
import { discardAndReload, unsigned } from "../context.js";
const props = defineProps({userId: String});
const admin = inject("admin"), page = ref(1), data = ref(null), selected = reactive(new Map());
const batch = reactive({field: "lv", value: "", confirmed: false});
const key = row => `${row.char_id}:${row.serial_no}`;
let base = {ids: [], field: "lv", value: "", confirmed: false};
async function load() {
  data.value = await admin.request(`${api.playerInstances}?id=${encodeURIComponent(props.userId)}&page=${page.value}`);
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
function saved(record) {
  const current = data.value.instances.find(row => key(row) === key(record));
  if (current) Object.assign(current, record);
  if (selected.has(key(record))) Object.assign(selected.get(key(record)), record);
}
function select(record, checked) {
  if (checked) selected.set(key(record), JSON.parse(JSON.stringify(record)));
  else selected.delete(key(record));
  if (batch.confirmed) stage();
}
function stage() {
  const desired = {...batch, ids: Array.from(selected.values(), row => ({
    char_id: row.char_id, serial_no: row.serial_no, revision: row.revision,
  }))};
  if (!desired.ids.length && !admin.queue.entries.has(`instance-batch:${encodeURIComponent(props.userId)}`)) return;
  admin.queue.stage(`instance-batch:${encodeURIComponent(props.userId)}`, base, desired, {}, async (_previous, next, versions) => {
    if (!next.confirmed || !next.ids.length || next.ids.length > 100)
      throw new Error("请勾选确认并选择 1 至 100 个实例");
    const value = unsigned(next.value, next.field);
    const result = await admin.post(api.playerInstances, {user_id: props.userId,
      changes: next.ids.map(row => ({char_id: row.char_id, serial_no: row.serial_no,
        expected: versions[key(row)] ?? row.revision, changes: {[next.field]: value}})),
    });
    result.instances.forEach(saved);
    return {...versions, ...Object.fromEntries(result.instances.map(row => [key(row), row.revision]))};
  }, snapshot => { base = snapshot; });
}
function discard() {
  if (admin.queue.discard(`instance-batch:${encodeURIComponent(props.userId)}`)) {
    batch.confirmed = false;
    base = {...batch, ids: Array.from(selected.values(), row => ({
      char_id: row.char_id, serial_no: row.serial_no, revision: row.revision,
    }))};
  }
}
function reload() {
  const prefix = `instance:${encodeURIComponent(props.userId)}:`;
  const keys = [...admin.queue.entries.keys()].filter(value => value.startsWith(prefix)
    || value === `instance-batch:${encodeURIComponent(props.userId)}`);
  discardAndReload(admin, keys, async () => {
    await load(); selected.clear(); Object.assign(batch, {field: "lv", value: "", confirmed: false});
    base = {...batch, ids: []};
  });
}
</script>
<template>
  <fieldset><legend>玩家角色实例</legend>
    <p>只改持有实例，不改技能、图鉴或模型定义。等级单独修改时按现有本地公式对齐累计经验；经验单独修改时推导等级。两项一起修改须一致，不发奖励、不扣材料。</p>
    <p>觉醒属性可独立调整；加护资格未配置时不开放开孔，不代表原版不能打孔。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="reload">重读实例（未保存修改需确认放弃）</button>
    <div v-if="data">
      <p>共 {{ data.total }} 个实例；本页 {{ data.instances.length }} 个，已选 {{ selected.size }} 个。</p>
      <div v-for="record in data.instances" :key="key(record)">
        <label><input type="checkbox" :checked="selected.has(key(record))" @change="select(record, $event.target.checked)">选择 {{ record.char_id }}/{{ record.serial_no }}</label>
        <InstanceRecord :record="record" :user-id="userId" @saved="saved" />
      </div>
      <div class="paging">
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="page <= 1" @click="admin.navigate(() => { page--; return load(); })">上一页实例</button>
        <span>{{ page }}</span>
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="page * data.page_size >= data.total" @click="admin.navigate(() => { page++; return load(); })">下一页实例</button>
      </div>
      <form @submit.prevent>
        <label>批量字段 <select v-model="batch.field" @change="stage"><option value="lv">等级</option><option value="exp">累计经验</option><option value="favorites">收藏（0/1）</option></select></label>
        <label>批量值 <input v-model="batch.value" type="number" min="0" max="2147483647" @input="stage"></label>
        <label><input v-model="batch.confirmed" type="checkbox" @change="stage">确认修改所选实例</label>
        <button class="btn btn-outline-primary btn-sm" type="button" @click="discard">取消未保存的批量修改</button>
      </form>
    </div>
  </fieldset>
</template>
