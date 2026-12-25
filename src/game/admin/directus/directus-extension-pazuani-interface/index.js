import { h, inject, watch, resolveComponent } from 'vue';

// Studio saves through its own client. Carry the snapshot in the form's edit
// payload, scoped to this tab. The hook consumes it before Directus writes.
function snapshotFields(collection, row) {
  if (collection === 'item_master') return ['use_item_id', 'name', 'txt', 'ctgry_id', 'icon_id'];
  if (collection.endsWith('_effects')) return Object.keys(row).filter(key => key.startsWith('em_'));
  return ['name', 'description'];
}
export default {
  id: 'pazuani-item-identity',
  name: '游戏资料编号与保存版本',
  icon: 'lock',
  types: ['bigInteger', 'integer'],
  component: {
    props: ['value', 'primaryKey', 'collection'],
    emits: ['setFieldValue'],
    setup(props, { emit }) {
      const values = inject('values');
      let original, key;
      watch(values, (row, previous) => {
        const id = row.item_id ?? row.type_index ?? row.id;
        if (id == null || String(id) !== String(props.primaryKey)) {
          original = undefined;
          return;
        }
        // Save-and-stay and discard both clear Studio's pending edits.
        const fields = snapshotFields(props.collection, row);
        if (!original || key !== id || (previous?._original && !row._original)) {
          key = id;
          original = Object.fromEntries(fields.map(field => [field, row[field]]));
        } else if (!row._original && fields.some(field => row[field] !== original[field])) {
          emit('setFieldValue', { field: '_original', value: original });
        }
      }, { immediate: true });
      return () => {
        const effects = {skills:'skill_effects', specials:'special_effects'}[props.collection];
        if (effects && props.value != null)
          return h(resolveComponent('router-link'), {to:'/content/'+effects+'/'+props.value},
            () => '查看效果 #'+props.value);
        return h('span', String(props.value ?? ''));
      };
    }
  }
};
