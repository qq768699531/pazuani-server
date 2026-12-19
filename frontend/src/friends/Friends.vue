<script setup>
import PlayerBrowser from "../players/PlayerBrowser.vue";
import Relations from "./Relations.vue";
</script>
<template>
  <PlayerBrowser title="好友管理" prefix="friend" v-slot="{ id }" prompt="选择玩家，查看好友和申请">
    <Relations :key="id" :id="id" />
  </PlayerBrowser>
</template>
