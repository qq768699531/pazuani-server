<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import PlayerEditor from "./PlayerEditor.vue";
import GachaConfig from "./GachaConfig.vue";
const admin = inject("admin"), page = ref(1), search = ref(""), id = ref(null);
const list = ref({players: [], total: 0, page_size: 50});
async function load() {
  list.value = await admin.request(`${api.players}?search=${encodeURIComponent(search.value)}&page=${page.value}`);
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <section>
    <h2>玩家存档</h2>
    <GachaConfig />
    <form @submit.prevent="admin.navigate(() => { page = 1; return load(); })"><label>玩家 ID <input v-model="search" maxlength="100"></label><button class="btn btn-outline-primary btn-sm">搜索</button></form>
    <p>共 {{ list.total }} 个玩家</p>
    <ul><li v-for="player in list.players" :key="player.user_id">
      <button class="btn btn-outline-primary btn-sm" type="button" @click="admin.navigate(() => id = player.user_id)">{{ player.user_id }} · 初始角色 {{ player.character_id }}</button>
    </li></ul>
    <div class="paging"><button class="btn btn-outline-primary btn-sm" type="button" :disabled="page <= 1" @click="admin.navigate(() => { page--; return load(); })">上一页</button>
      <span>第 {{ page }} 页</span><button class="btn btn-outline-primary btn-sm" type="button" :disabled="page * list.page_size >= list.total" @click="admin.navigate(() => { page++; return load(); })">下一页</button></div>
    <PlayerEditor v-if="id !== null" :key="id" :id="id" />
  </section>
</template>
