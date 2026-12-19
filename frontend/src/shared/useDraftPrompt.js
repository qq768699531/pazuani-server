import { inject, onUnmounted, watch } from "vue";

export function useDraftPrompt(dirty, message) {
  const { unsavedPrompt } = inject("admin");
  function clear() {
    if (unsavedPrompt.value === message) unsavedPrompt.value = "";
  }
  watch(dirty, value => {
    if (value) unsavedPrompt.value = message;
    else clear();
  });
  onUnmounted(clear);
}
