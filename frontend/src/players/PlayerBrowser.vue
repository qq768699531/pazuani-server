<script setup>
import AtlasLayout from "../shared/AtlasLayout.vue";
import AtlasHeader from "../shared/AtlasHeader.vue";
import Pagination from "../shared/Pagination.vue";
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
defineProps({ prompt: String, prefix: String });
const busy = ref(false);
const admin = inject("admin"), page = ref(1), search = ref(""), id = ref(null);
const list = ref({players: [], total: 0, page_size: 50});
const requestedSize = ref(null), applied = ref("");
function resizePage(size, target) {
  requestedSize.value = size;
  load(target, applied.value).catch(error => { admin.status.value = error.message; });
}
async function load(target = page.value, term = search.value) {
  if (busy.value) return;
  busy.value = true;
  try {
    const limit = requestedSize.value ? `&page_size=${requestedSize.value}` : "";
    list.value = await admin.request(`${api.players}?search=${encodeURIComponent(term)}&page=${target}${limit}`);
    applied.value = term;
    page.value = target;
  } finally { busy.value = false; }
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <AtlasLayout :page-size="list.page_size" @resize-page="resizePage" label="玩家存档" :page="page" :selection="id" :busy="busy">
    <template #list>
      <AtlasHeader title="玩家存档" :total="list.total" unit="玩家" />
      <form class="input-group mb-2" @submit.prevent="admin.navigate(() => load(1))">
        <input class="form-control" type="search" aria-label="玩家 ID" placeholder="玩家 ID" v-model="search" maxlength="100">
        <button class="btn btn-outline-primary" :disabled="busy">搜索</button>
      </form>
      <div :key="page" class="atlas-list player-list">
        <button v-for="player in list.players" :key="player.user_id" class="atlas-entry text-entry"
          :aria-pressed="id === player.user_id" type="button" @click="admin.navigate(() => id = player.user_id)">
          <strong class="text-break" :title="player.user_id">{{ player.user_id }}</strong><small>初始角色 {{ player.character_id }}</small>
        </button>
        <p v-if="!busy && !list.total" class="text-center text-body-secondary my-4">没有匹配玩家</p>
      </div>
      <Pagination v-if="list.total > list.page_size" :prefix="prefix" :busy="busy" label="玩家" :page="page"
        :pages="Math.ceil(list.total / list.page_size)" :load="load" />
    </template>
    <section>
      <p v-if="id === null" class="text-body-secondary my-4 text-center">{{ prompt }}</p>
      <slot v-else :id="id" />
    </section>
  </AtlasLayout>
</template>
