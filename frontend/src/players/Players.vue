<script setup>
import PlayerBrowser from "./PlayerBrowser.vue";
import PlayerEditor from "./PlayerEditor.vue";
</script>
<template>
  <PlayerBrowser title="玩家管理" prefix="player" v-slot="{ id }" prompt="选择玩家，查看并编辑存档">
    <PlayerEditor :key="id" :id="id" />
  </PlayerBrowser>
</template>
