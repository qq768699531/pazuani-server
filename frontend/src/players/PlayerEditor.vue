<script setup>
import { api } from "./api.js";
import { inject, reactive, ref, watch } from "vue";
import { unsigned } from "../context.js";
import PlayerItem from "./PlayerItem.vue";
import PlayerState from "./PlayerState.vue";
import MailRecord from "./MailRecord.vue";
import PlayerInstances from "./PlayerInstances.vue";
import PlayerFormation from "./PlayerFormation.vue";
import PlayerTutorial from "./PlayerTutorial.vue";

const tabs = [["state", "资料与进度"], ["assets", "钱包与道具"], ["instances", "武将实例"],
  ["formation", "编队"], ["tutorial", "教程"], ["mail", "邮件"]];
const tab = ref("state");
const props = defineProps({id: {type: String, required: true}});
const admin = inject("admin"), data = ref(null), wallet = reactive({money: "", anitama: ""});
let walletBase;
const snap = object => Object.fromEntries(Object.entries(object).map(([key, value]) => [key, String(value)]));
async function load(id) {
  const result = await admin.request(`${api.player}?id=${encodeURIComponent(id)}`);
  data.value = result;
  if (result.wallet) {
    Object.assign(wallet, result.wallet);
    walletBase = snap(wallet);
  }
}
watch(() => props.id, id => load(id).catch(error => { data.value = null; admin.status.value = error.message; }), {immediate: true});
function stageWallet() {
  if (!data.value?.wallet) return;
  const record = data.value, userId = record.user_id;
  admin.queue.stage(`wallet:${userId}`, walletBase, snap(wallet), record.wallet, async (_base, next, expected) => {
    const values = {money: unsigned(next.money, "金币"), anitama: unsigned(next.anitama, "安魂玉")};
    await admin.post(api.player, {user_id: userId, changes: {wallet: {...values, expected}}});
    return values;
  }, (saved, values) => { walletBase = saved; record.wallet = values; });
}
</script>
<template>
  <div v-if="data">
    <h3>玩家 {{ data.user_id }} · 初始角色 {{ data.character_id }}</h3>
    <nav class="nav nav-tabs mb-3" aria-label="玩家数据">
      <button v-for="[key, label] in tabs" :key="key" type="button" class="nav-link"
        :class="{active: key === tab}" :aria-pressed="key === tab"
        @click="admin.navigate(() => tab = key)">{{ label }}</button>
    </nav>
    <PlayerState v-if="tab === 'state'" :user-id="id" />
    <PlayerInstances v-if="tab === 'instances'" :user-id="id" />
    <PlayerFormation v-if="tab === 'formation'" :user-id="id" />
    <PlayerTutorial v-if="tab === 'tutorial'" :user-id="id" />
    <div v-show="tab === 'assets'">
    <form v-if="data.wallet" @submit.prevent><fieldset><legend>钱包</legend>
      <label>金币 <input v-model="wallet.money" type="number" min="0" max="2147483647" @input="stageWallet"></label>
      <label>安魂玉 <input v-model="wallet.anitama" type="number" min="0" max="2147483647" @input="stageWallet"></label>
    </fieldset></form>
    <p v-else>暂无钱包</p>
    <fieldset><legend>玩家道具快照</legend><p>最多显示前 200 项；编辑已有项，不创建道具主数据。</p>
      <PlayerItem v-for="item in data.items" :key="`${id}:${item.id}`" :user-id="id" :item="item" />
    </fieldset>
    </div>
    <div v-show="tab === 'mail'">
    <fieldset><legend>最近 100 封邮件</legend>
      <MailRecord v-for="mail in data.mail" :key="mail.uid" :record="mail" :user-id="id" />
    </fieldset>
    </div>
  </div>
</template>
