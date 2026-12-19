<script setup>
import TextAtlas from "../shared/TextAtlas.vue";
import { api } from "./api.js";
import { inject, ref } from "vue";

defineProps({prompt: String, prefix: String, title: String});
const admin = inject("admin"), id = ref(null);
async function loadPage(page, search, size) {
  const list = await admin.request(`${api.players}?search=${encodeURIComponent(search)}&page=${page}&page_size=${size}`);
  return {total: list.total, page_size: list.page_size, entries: list.players.map(player => ({
    id: player.user_id, name: player.user_id, meta: "初始角色 " + player.character_id,
  }))};
}
</script>

<template>
  <TextAtlas :title="title" unit="玩家" :prefix="prefix" placeholder="玩家 ID" empty="暂无玩家存档"
    :selection="id" :load-page="loadPage" @select="value => admin.navigate(() => id = value)">
    <section>
      <p v-if="id === null" class="text-body-secondary my-4 text-center">{{ prompt }}</p>
      <slot v-else :id="id" />
    </section>
  </TextAtlas>
</template>
