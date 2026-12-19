<script setup>
import { onBeforeUnmount, provide, ref } from "vue";
import Characters from "./characters/Characters.vue";
import Stars from "./stars/Stars.vue";
import Skills from "./skills/Skills.vue";
import PoolEditor from "./players/PoolEditor.vue";
import Items from "./items/Items.vue";
import Friends from "./friends/Friends.vue";
import Players from "./players/Players.vue";
import BundleEditor from "./BundleEditor.vue";
import { createAdmin } from "./context.js";

const admin = createAdmin();
provide("admin", admin);
const view = ref("characters");
const definitionVersion = ref(0);
window.addEventListener("beforeunload", admin.beforeUnload);
onBeforeUnmount(() => window.removeEventListener("beforeunload", admin.beforeUnload));
</script>

<template>
  <header class="navbar navbar-dark bg-dark">
    <div class="container-fluid px-3 px-lg-4">
      <div class="d-lg-flex align-items-center"><h1 class="navbar-brand mb-0">游戏管理后台</h1><p class="text-white-50 mb-0 small">无登录保护：受信任局域网内的设备可修改数据。</p></div>
    </div>
  </header>
  <main class="container-fluid px-3 px-lg-4 py-3">
    <nav class="nav nav-pills gap-2" aria-label="管理领域">
      <button v-for="[id, label] in [['characters', '武将图鉴'], ['stars', '星级定义'], ['skills', '技能与必杀'], ['items', '道具主表'], ['players', '玩家管理'], ['friends', '好友管理'], ['pools', '卡池管理'], ['bundles', '资源包编辑']]" :key="id"
        class="nav-link" :class="{active: view === id}" type="button" :aria-current="view === id ? 'page' : undefined" @click="admin.navigate(() => view = id)">{{ label }}</button>
    </nav>
    <p id="status" class="alert alert-info py-2" role="status" aria-live="polite">{{ admin.status.value }}</p>
    <Characters v-show="view === 'characters'" :definition-version="definitionVersion" />
    <Stars v-show="view === 'stars'" @changed="definitionVersion++" />
    <Skills v-show="view === 'skills'" />
    <KeepAlive><PoolEditor v-if="view === 'pools'" /></KeepAlive>
    <Items v-if="view === 'items'" />
    <Friends v-if="view === 'friends'" />
    <Players v-show="view === 'players'" />
    <KeepAlive><BundleEditor v-if="view === 'bundles'" /></KeepAlive>
  </main>
</template>
