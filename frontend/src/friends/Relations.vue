<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
const props = defineProps({ id: { type: String, required: true } });
const admin = inject("admin");
const state = ref(null), target = ref(""), loading = ref(false);
async function load() {
  loading.value = true;
  try {
    state.value = await admin.request(api.friends + "?id=" + encodeURIComponent(props.id));
  } catch (error) { admin.status.value = error.message; }
  finally { loading.value = false; }
}
onMounted(load);

async function change(action, other) {
  if (action === "remove" && !confirm(`确认解除 ${props.id} 与 ${other} 的好友关系？`)) return;
  admin.definitionBusy.value = true;
  try {
    state.value = await admin.post(api.friends, {
      user_id: props.id, target: other, action, expected: state.value.revision,
    });
    if (action === "request") target.value = "";
    admin.status.value = "好友关系已更新";
  } catch (error) { admin.status.value = error.message; }
  finally { admin.definitionBusy.value = false; }
}
</script>
<template>
  <fieldset :disabled="loading || admin.definitionBusy.value">
    <h2>好友管理 · {{ id }}</h2>
    <button class="btn btn-outline-secondary btn-sm" @click="load">重新读取</button>
    <template v-if="state">
      <form class="my-3" @submit.prevent="change('request', target)">
        <label>目标玩家 ID <input v-model="target" required maxlength="256"></label>
        <button class="btn btn-primary btn-sm" :disabled="target === id">发送申请</button>
      </form>
      <h3>好友（{{ state.friends.length }} / {{ state.capacity }}）</h3>
      <p v-for="row in state.friends" :key="row.user_id">
        {{ row.user_id }} · {{ new Date(row.since * 1000).toLocaleString() }}
        <button class="btn btn-outline-danger btn-sm" @click="change('remove', row.user_id)">解除好友</button>
      </p>
      <h3>收到的申请（{{ state.incoming.length }}）</h3>
      <p v-for="other in state.incoming" :key="other">{{ other }}
        <button class="btn btn-primary btn-sm" @click="change('approve', other)">同意</button>
        <button class="btn btn-outline-danger btn-sm" @click="change('reject', other)">拒绝</button>
      </p>
      <h3>发出的申请（{{ state.outgoing.length }}）</h3>
      <p v-for="other in state.outgoing" :key="other">{{ other }}
        <button class="btn btn-outline-secondary btn-sm" @click="change('cancel', other)">撤回</button>
      </p>
    </template>
  </fieldset>
</template>
