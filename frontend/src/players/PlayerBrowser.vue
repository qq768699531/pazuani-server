<script setup>
import { querySuffix } from "../shared/atlasOptions.js";
import TextAtlas from "../shared/TextAtlas.vue";
import { api } from "./api.js";
import { inject, ref } from "vue";

defineProps({prompt: String, prefix: String, title: String});
const admin = inject("admin"), id = ref(null);
const fields = {user_id: {label: "玩家 ID"}, character_id: {label: "初始角色 ID", number: true}};
async function loadPage(page, search, size, options) {
  const list = await admin.request(`${api.players}?search=${encodeURIComponent(search)}&page=${page}&page_size=${size}${querySuffix(options)}`);
  return {total: list.total, page_size: list.page_size, entries: list.players.map(player => ({
    id: player.user_id, name: player.user_id, meta: "初始角色 " + player.character_id,
  }))};
}
</script>

<template>
  <TextAtlas :title="title" unit="玩家" :prefix="prefix" placeholder="玩家 ID" empty="暂无玩家存档"
    :selection="id" :fields="fields" :load-page="loadPage" @select="value => admin.navigate(() => id = value)">
    <section>
      <p v-if="id === null" class="text-body-secondary my-4 text-center">{{ prompt }}</p>
      <slot v-else :id="id" />
    </section>
  </TextAtlas>
</template>
