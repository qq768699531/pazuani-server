<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import { discardAndReload, unsigned } from "../context.js";
const props = defineProps({userId: String});
const admin = inject("admin"), data = ref(null), values = ref(null), error = ref(""), tableId = ref("");
const clone = value => JSON.parse(JSON.stringify(value));
let base, revision;
async function load() {
  data.value = await admin.request(`${api.playerFormation}?id=${encodeURIComponent(props.userId)}`);
  error.value = "";
  values.value = clone(data.value.values); base = clone(values.value); revision = data.value.revision;
}
onMounted(() => load().catch(failure => { error.value = failure.message; }));
const choice = slot => slot === null ? "" : `${slot.id}:${slot.sn}`;
function setSlot(table, index, value) {
  if (!value) table.slotList[index] = null;
  else { const [id, sn] = value.split(":").map(Number); table.slotList[index] = {id, sn}; }
  stage();
}
function stage() {
  admin.queue.stage(`formation:${encodeURIComponent(props.userId)}`, base, values.value, revision, async (previous, next, expected) => {
    const changes = {};
    if (previous.equip_tbl_id !== next.equip_tbl_id) changes.equip_tbl_id = next.equip_tbl_id;
    const tables = next.tables.filter(table => JSON.stringify(table) !== JSON.stringify(
      previous.tables.find(old => old.tblId === table.tblId)));
    if (tables.length) changes.tables = tables;
    return (await admin.post(api.playerFormation, {user_id: props.userId, changes, expected})).revision;
  }, (saved, token) => { base = saved; revision = token; });
}
function addTable() {
  try {
    const id = unsigned(tableId.value, "编队编号");
    if (values.value.tables.some(table => table.tblId === id)) throw new Error("编队编号已存在");
    values.value.tables.push({tblId: id, slotList: Array(5).fill(null)}); stage();
  } catch (failure) { admin.status.value = failure.message; }
}
</script>
<template>
  <fieldset><legend>五槽编队</legend>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="discardAndReload(admin, [`formation:${encodeURIComponent(userId)}`], load)">重读编队（未保存修改需确认放弃）</button>
    <p v-if="error">{{ error }}</p>
    <div v-if="values">
      <p>每槽只能引用该玩家持有的实例，同一队不可重复；当前队至少保留一个角色。</p>
      <label>当前编队 <select v-model="values.equip_tbl_id" @change="stage">
        <option v-for="table in values.tables" :key="table.tblId" :value="table.tblId">{{ table.tblId }}</option>
      </select></label>
      <fieldset v-for="table in values.tables" :key="table.tblId"><legend>编队 {{ table.tblId }}</legend>
        <label v-for="(slot, index) in table.slotList" :key="index">槽 {{ index + 1 }}
          <select :value="choice(slot)" @change="setSlot(table, index, $event.target.value)">
            <option value="">空槽</option>
            <option v-for="owned in data.choices" :key="choice(owned)" :value="choice(owned)">{{ owned.name || '定义缺失' }} · {{ owned.id }}/{{ owned.sn }}</option>
          </select>
        </label>
      </fieldset>
      <label>新编队编号 <input v-model="tableId" type="number" min="0" max="2147483647"></label>
      <button class="btn btn-outline-primary btn-sm" type="button" @click="addTable">添加编队</button>
    </div>
  </fieldset>
</template>
