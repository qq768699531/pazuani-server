<script setup>
const props = defineProps({label: String, placeholder: String, inputId: String, busy: Boolean,
  applied: String, live: Boolean});
const query = defineModel({type: String, default: ""});
const emit = defineEmits(["search"]);
function update(value, clear = false) {
  query.value = value;
  if (props.live || clear) emit("search", value);
}
</script>

<template>
  <component :is="live ? 'div' : 'form'" class="input-group mb-2" role="search" @submit.prevent="emit('search', query)">
    <input :id="inputId" :value="query" type="search" class="form-control" :maxlength="live ? undefined : 100"
      :aria-label="label" :placeholder="placeholder" :disabled="busy" @input="update($event.target.value)">
    <button v-if="!live" class="btn btn-outline-primary" type="submit" :disabled="busy">搜索</button>
    <button class="btn btn-outline-secondary" type="button" :disabled="busy || !(query || applied)"
      @click="update('', true)">清除</button>
  </component>
</template>
