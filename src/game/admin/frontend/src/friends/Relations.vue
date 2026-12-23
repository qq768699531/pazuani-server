<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
const props = defineProps({ id: { type: String, required: true } });
const admin = inject("admin");
const state = ref(null), loading = ref(false);
async function load() {
  loading.value = true;
  try {
    state.value = await admin.request(api.friends + "?id=" + encodeURIComponent(props.id));
  } catch (error) { admin.status.value = error.message; }
  finally { loading.value = false; }
}
onMounted(load);
</script>
<template>
  <fieldset :disabled="loading || admin.definitionBusy.value">
    <h2>好友管理 · {{ id }}</h2>
    <template v-if="state">
      <h3>好友（{{ state.friends.length }} / {{ state.capacity }}）</h3>
      <p v-for="row in state.friends" :key="row.user_id">
        {{ row.user_id }} · {{ new Date(row.since * 1000).toLocaleString() }}
      </p>
      <h3>收到的申请（{{ state.incoming.length }}）</h3>
      <p v-for="other in state.incoming" :key="other">{{ other }}
      </p>
      <h3>发出的申请（{{ state.outgoing.length }}）</h3>
      <p v-for="other in state.outgoing" :key="other">{{ other }}
      </p>
    </template>
  </fieldset>
</template>
