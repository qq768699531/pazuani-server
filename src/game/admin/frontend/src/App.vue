<script setup>
import StateIcon from "./shared/StateIcon.vue";
import { onBeforeUnmount, provide, ref } from "vue";
import CharaBoost from "./CharaBoost.vue";
import Gifts from "./Gifts.vue";
import LoginRewards from "./LoginRewards.vue";
import Stories from "./Stories.vue";
import Atlas from "./characters/Atlas.vue";
import Characters from "./characters/Characters.vue";
import Skills from "./skills/Skills.vue";
import PoolEditor from "./players/PoolEditor.vue";
import Items from "./items/Items.vue";
import Friends from "./friends/Friends.vue";
import Players from "./players/Players.vue";
import { createAdmin } from "./context.js";

const admin = createAdmin();
const role = document.querySelector('meta[name="portal-role"]')?.content;
const operations = role === "admin" || !role;
onBeforeUnmount(admin.watchVersions());
provide("admin", admin);
const view = ref("characters");
const focus = ref();
function navigate(id, recordId) {
  if (!operations && ["players", "friends", "pools", "boost", "loginRewards", "gifts"].includes(id)) return;
  admin.navigate(() => {
    focus.value = recordId;
    view.value = id;
  });
}
window.addEventListener("beforeunload", admin.beforeUnload);
onBeforeUnmount(() => window.removeEventListener("beforeunload", admin.beforeUnload));
</script>

<template>
  <header class="navbar navbar-dark bg-dark">
    <div class="container-fluid flex-nowrap px-3">
      <h1 class="navbar-brand mb-0">游戏管理后台</h1>
      <a v-if="role" href="/admin/" class="text-light me-3">返回图鉴</a>
      <p id="status" class="small text-light mb-0" role="status" aria-live="polite">
        <StateIcon v-if="['待保存', '保存中', '保存后切换'].includes(admin.status.value)" :label="admin.status.value" />
        <StateIcon v-else-if="/已保存$|^已保存道具$/.test(admin.status.value)" icon="done" :label="admin.status.value" />
        <template v-else>{{ admin.status.value }}</template>
      </p>
    </div>
  </header>
  <main class="container-fluid px-2 px-lg-3 py-2">
    <nav class="nav nav-pills gap-1" aria-label="管理领域">
      <button v-for="[id, label] in [['characters', '武将图鉴'], ['models', '模型资源库'], ['skills', '技能图鉴'], ['skillEffects', '技能效果图鉴'], ['specials', '必杀图鉴'], ['items', '道具图鉴'], ['stories', '剧情图鉴'], ...(operations ? [['players', '玩家管理'], ['friends', '好友管理'], ['pools', '卡池管理'], ['boost', '武将加成'], ['loginRewards', '登录奖励'], ['gifts', '礼包管理']] : [])]" :key="id"
        class="nav-link" :class="{active: view === id}" type="button" :aria-current="view === id ? 'page' : undefined" @click="navigate(id)">{{ label }}</button>
    </nav>
    <Characters v-if="view === 'characters'" :focus="focus" />
    <Atlas v-if="view === 'models'" :focus="focus" @open="navigate" />
    <KeepAlive>
      <Skills v-if="view === 'skills' || view === 'skillEffects'" :key="view" kind="skill"
        :effects-only="view === 'skillEffects'" :focus="focus" @open="navigate" />
    </KeepAlive>
    <KeepAlive><Skills v-if="view === 'specials'" kind="special" /></KeepAlive>
    <KeepAlive><PoolEditor v-if="view === 'pools'" /></KeepAlive>
    <KeepAlive><Stories v-if="view === 'stories'" @open="navigate" /></KeepAlive>
    <CharaBoost v-if="view === 'boost'" />
    <Gifts v-if="view === 'gifts'" />
    <LoginRewards v-if="view === 'loginRewards'" />
    <Items v-if="view === 'items'" />
    <Friends v-if="view === 'friends'" />
    <Players v-if="operations" v-show="view === 'players'" />
  </main>
</template>
