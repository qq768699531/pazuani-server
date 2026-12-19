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
const draft = reactive({subject: "", body: "", money: "", anitama: ""});
let walletBase, draftBase, draftRevision;
const snap = object => Object.fromEntries(Object.entries(object).map(([key, value]) => [key, String(value)]));
async function load(id) {
  const result = await admin.request(`${api.player}?id=${encodeURIComponent(id)}`);
  data.value = result;
  Object.assign(wallet, result.wallet || {money: 0, anitama: 0});
  Object.assign(draft, result.draft || {subject: "", body: "", money: 0, anitama: 0});
  delete draft.revision;
  walletBase = snap(wallet); draftBase = snap(draft); draftRevision = result.draft?.revision ?? null;
}
watch(() => props.id, id => load(id).catch(error => { data.value = null; admin.status.value = error.message; }), {immediate: true});
function stageWallet() {
  if (!data.value) return;
  const record = data.value, userId = record.user_id;
  admin.queue.stage(`wallet:${userId}`, walletBase, snap(wallet), record.wallet, async (_base, next, expected) => {
    const values = {money: unsigned(next.money, "金币"), anitama: unsigned(next.anitama, "安魂玉")};
    await admin.post(api.player, {user_id: userId, changes: {wallet: {...values, expected}}});
    return values;
  }, (saved, values) => { walletBase = saved; record.wallet = values; });
}
function stageDraft() {
  if (!data.value) return;
  const userId = data.value.user_id;
  admin.queue.stage(`mail-draft:${userId}`, draftBase, snap(draft), draftRevision, async (_base, next, expected) => {
    return (await admin.post(api.mailDraft, {user_id: userId,
      draft: {...next, money: unsigned(next.money, "金币附件"), anitama: unsigned(next.anitama, "安魂玉附件")}, expected})).revision;
  }, (saved, revision) => { draftBase = saved; draftRevision = revision; });
}
async function sendMail() {
  if (admin.mailSending.value) return;
  if (admin.queue.pending()) { admin.status.value = "请等待保存完成后再投递"; return; }
  const pending = admin.pendingMail.value;
  if (pending && pending.user_id !== props.id) { admin.status.value = `玩家 ${pending.user_id} 的邮件投递结果未确认，请先返回重试原邮件`; return; }
  if (!confirm(pending ? `重试之前未确认的邮件“${pending.subject}”？` : `确定向玩家 ${props.id} 投递邮件和附件？`)) return;
  try {
    if (!pending) {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      admin.pendingMail.value = {user_id: props.id, uid: Array.from(bytes, value => value.toString(16).padStart(2, "0")).join(""),
        received_at: new Date().toISOString(), subject: draft.subject, body: draft.body,
        money: unsigned(draft.money, "金币附件"), anitama: unsigned(draft.anitama, "安魂玉附件")};
    }
    admin.mailSending.value = true;
    await admin.post(api.mail, admin.pendingMail.value);
    admin.pendingMail.value = null;
    admin.status.value = "邮件已投递";
    try {
      const refreshed = await admin.request(`${api.player}?id=${encodeURIComponent(props.id)}`);
      data.value.mail = refreshed.mail;
    } catch (error) { admin.status.value = `邮件已投递，但刷新列表失败：${error.message}`; }
  } catch (error) { admin.status.value = `${error.message}；可重试之前的原邮件以避免重复投递`; }
  finally { admin.mailSending.value = false; }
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
    <form @submit.prevent><fieldset><legend>钱包</legend>
      <p>{{ data.wallet ? '已有钱包' : '钱包尚不存在；修改后将创建钱包' }}</p>
      <label>金币 <input v-model="wallet.money" type="number" min="0" max="2147483647" @input="stageWallet"></label>
      <label>安魂玉 <input v-model="wallet.anitama" type="number" min="0" max="2147483647" @input="stageWallet"></label>
    </fieldset></form>
    <fieldset><legend>玩家道具快照</legend><p>最多显示前 200 项；编辑已有项，不创建道具主数据。</p>
      <PlayerItem v-for="item in data.items" :key="`${id}:${item.id}`" :user-id="id" :item="item" />
    </fieldset>
    </div>
    <div v-show="tab === 'mail'">
    <fieldset><legend>最近 100 封邮件</legend>
      <MailRecord v-for="mail in data.mail" :key="mail.uid" :record="mail" :user-id="id" />
    </fieldset>
    <form @submit.prevent="sendMail"><fieldset><legend>发送邮件</legend>
      <label>主题 <input v-model="draft.subject" maxlength="100" required @input="stageDraft"></label>
      <label>正文 <textarea v-model="draft.body" maxlength="4000" @input="stageDraft"></textarea></label>
      <label>金币附件 <input v-model="draft.money" type="number" min="0" max="2147483647" required @input="stageDraft"></label>
      <label>安魂玉附件 <input v-model="draft.anitama" type="number" min="0" max="2147483647" required @input="stageDraft"></label>
      <button class="btn btn-outline-primary btn-sm" :disabled="admin.mailSending.value">确认投递</button>
    </fieldset></form>
    </div>
  </div>
</template>
