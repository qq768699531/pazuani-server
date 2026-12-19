import { inject, ref, watch } from "vue";

// Each set of values has one server revision, even when edited on multiple tabs.
export function useCharacterValues(props, queueKey, endpoint, onSaved) {
  const admin = inject("admin");
  const form = ref({});
  let base, revision;
  watch(() => [props.id, props.values, props.revision], () => {
    form.value = {...props.values};
    base = {...props.values};
    revision = props.revision;
  }, {immediate: true});

  function stage() {
    const id = props.id;
    admin.queue.stage(`${queueKey}:${id}`, base, form.value, revision, (previous, next, expected) => {
      const changes = Object.fromEntries(Object.entries(next).filter(([key, value]) => value !== previous[key]));
      return admin.post(endpoint, {id, changes, expected: typeof expected === "string" ? expected : expected.revision});
    }, (saved, result) => {
      if (id === props.id) {
        for (const key of Object.keys(saved))
          if (form.value[key] === saved[key]) form.value[key] = result.values[key];
        base = result.values;
        revision = result.revision;
        onSaved?.(result);
      }
      return result.values;
    });
  }
  return {form, stage};
}
