import { h, inject, watch } from 'vue';

// Studio saves through its own client. Carry the snapshot in the form's edit
// payload, scoped to this tab. The hook consumes it before Directus writes.
const fields = ['use_item_id', 'name', 'txt', 'ctgry_id', 'icon_id'];
export default {
  id: 'pazuani-item-identity',
  name: '道具使用类型（只读）',
  icon: 'lock',
  types: ['bigInteger', 'integer'],
  component: {
    props: ['value', 'primaryKey', 'collection'],
    emits: ['setFieldValue'],
    setup(props, { emit }) {
      const values = inject('values');
      let original, key;
      watch(values, (row, previous) => {
        if (props.collection !== 'item_master' || row.item_id == null ||
            String(row.item_id) !== String(props.primaryKey)) {
          original = undefined;
          return;
        }
        // Save-and-stay and discard both clear Studio's pending edits.
        if (!original || key !== row.item_id || (previous?._original && !row._original)) {
          key = row.item_id;
          original = Object.fromEntries(fields.map(field => [field, row[field]]));
        } else if (!row._original && fields.some(field => row[field] !== original[field])) {
          emit('setFieldValue', { field: '_original', value: original });
        }
      }, { immediate: true });
      return () => h('span', String(props.value ?? ''));
    }
  }
};
