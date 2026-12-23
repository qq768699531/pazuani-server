<script setup>
import ResourceCard from "../shared/ResourceCard.vue";
import { api } from "./api.js";
import { inject, ref } from "vue";
import { unsigned } from "../context.js";
const props = defineProps({ userId: {type: String, required: true}, item: {type: Object, required: true} });
const admin = inject("admin"), quantity = ref(String(props.item.quantity));
let base = {quantity: quantity.value};
function stage() {
  const userId = props.userId, id = props.item.id;
  admin.queue.stage(`item:${userId}:${id}`, base, {quantity: String(quantity.value)}, null, async (previous, next) => {
    await admin.post(api.player, {user_id: userId, changes: {items: [{id,
      quantity: unsigned(next.quantity, "道具数量"), expected: unsigned(previous.quantity, "原道具数量")}]}});
    return null;
  }, saved => { base = saved; });
}
</script>
<template>
  <label><ResourceCard kind="item" :entry="item" />
    <input v-model="quantity" type="number" min="0" max="2147483647" :aria-label="`道具 ${item.id} 数量`" @input="stage">
  </label>
</template>
