<script setup>
import { onBeforeUnmount, provide, ref } from "vue";
import Atlas from "./characters/Atlas.vue";
import Characters from "./characters/Characters.vue";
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
const seed = ref(null);
function navigate(id, model = null) {
  admin.navigate(() => {
    seed.value = model;
    view.value = id;
  });
}
window.addEventListener("beforeunload", admin.beforeUnload);
onBeforeUnmount(() => window.removeEventListener("beforeunload", admin.beforeUnload));
</script>

<template>
  <header class="navbar navbar-dark bg-dark">
    <div class="container-fluid px-3 px-lg-4">
      <h1 class="navbar-brand mb-0">游戏管理后台</h1>
    </div>
  </header>
  <main class="container-fluid px-3 px-lg-4 py-3">
    <nav class="nav nav-pills gap-2" aria-label="管理领域">
      <button v-for="[id, label] in [['characters', '武将图鉴'], ['monsters', '妖魔图鉴'], ['models', '模型资源库'], ['skills', '技能图鉴'], ['specials', '必杀图鉴'], ['items', '道具主表'], ['players', '玩家管理'], ['friends', '好友管理'], ['pools', '卡池管理'], ['bundles', '资源包编辑']]" :key="id"
        class="nav-link" :class="{active: view === id}" type="button" :aria-current="view === id ? 'page' : undefined" @click="navigate(id)">{{ label }}</button>
    </nav>
    <p id="status" class="alert alert-info py-2" role="status" aria-live="polite">{{ admin.status.value }}</p>
    <Characters v-if="view === 'characters'" />
    <Atlas v-if="view === 'models' || view === 'monsters'" :key="view" :kind="view" :seed="seed" @create="navigate('monsters', $event)" />
    <KeepAlive><Skills v-if="view === 'skills'" kind="skill" /></KeepAlive>
    <KeepAlive><Skills v-if="view === 'specials'" kind="special" /></KeepAlive>
    <KeepAlive><PoolEditor v-if="view === 'pools'" /></KeepAlive>
    <Items v-if="view === 'items'" />
    <Friends v-if="view === 'friends'" />
    <Players v-show="view === 'players'" />
    <KeepAlive><BundleEditor v-if="view === 'bundles'" /></KeepAlive>
  </main>
</template>
