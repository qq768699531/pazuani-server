<script setup>
import { onBeforeUnmount, provide, ref } from "vue";
import Characters from "./components/Characters.vue";
import Skills from "./components/Skills.vue";
import Players from "./components/Players.vue";
import { createAdmin } from "./context.js";

const admin = createAdmin();
provide("admin", admin);
const view = ref("characters");
window.addEventListener("beforeunload", admin.beforeUnload);
onBeforeUnmount(() => window.removeEventListener("beforeunload", admin.beforeUnload));
</script>

<template>
  <header><h1>游戏管理后台</h1><p>无登录保护：受信任局域网内的设备可修改数据。</p></header>
  <main>
    <nav aria-label="管理领域">
      <button v-for="[id, label] in [['characters', '武将与星级'], ['skills', '技能与必杀'], ['players', '玩家 / 实例 / 编队 / 教程 / 邮件']]" :key="id"
        type="button" :aria-current="view === id ? 'page' : undefined" @click="admin.navigate(() => view = id)">{{ label }}</button>
      <span>道具主表 / 好友：尚未实现</span>
    </nav>
    <p id="status" role="status" aria-live="polite">{{ admin.status.value }}</p>
    <Characters v-show="view === 'characters'" />
    <Skills v-show="view === 'skills'" />
    <Players v-show="view === 'players'" />
  </main>
</template>
