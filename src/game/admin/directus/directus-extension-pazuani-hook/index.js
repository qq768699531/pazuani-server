// Directus 12.8 runs items.update filters before its own transaction.
// Supply an outer transaction so reading the original and writing the revision share the lock.
const editable = ['name', 'txt', 'ctgry_id', 'icon_id'];
const fields = ['use_item_id', ...editable];
const number = value => ['number','string'].includes(typeof value)
  && /^(0|[1-9][0-9]{0,9})$/.test(String(value)) && Number(value) < 2 ** 31;

export function checkedChanges(body, current) {
  const { _original, ...changes } = body;
  if (!current || !_original || fields.some(key => _original[key] == null ||
      String(current[key]) !== String(_original[key]))) return null;
  if (!Object.keys(changes).length || Object.keys(changes).some(key => !editable.includes(key)))
    throw new Error('只能编辑名称、说明、类别和图标');
  const row = { ...current, ...changes };
  // Same constraints as database/admin_items.py. No inventory or use-type changes.
  for (const key of ['use_item_id', 'ctgry_id', 'icon_id']) {
    if (!number(row[key])) throw new Error('编号须为 0 到 2147483647 之间的整数');
    if (key in changes) changes[key] = Number(row[key]);
  }
  for (const key of ['name','txt']) {
    const value = row[key];
    if (typeof value !== 'string' || !value.isWellFormed() || value.includes('\0')
        || [...value].length > (key === 'name' ? 128 : 2048)
        || (key === 'name' && !value.trim())) throw new Error('请检查道具名称和说明');
  }
  return changes;
}

export default function register({ init, filter }, { database, services }) {
  const approved = new WeakSet();
  const deny = () => {
    throw Object.assign(new Error('道具只允许通过单条编辑表单更新'),
      { name: 'DirectusError', code: 'FORBIDDEN', status: 403 });
  };
  filter('item_master.items.create', deny);
  filter('item_master.items.delete', deny);
  filter('item_master.items.update', (data, meta, context) => {
    if (!approved.delete(context.database)) deny();
    return data;
  });

  init('routes.before', ({ app }) => {
    app.patch('/items/item_master/:id', async (req, res, next) => {
      const reject = (status, message) => res.status(status).json({ errors: [{ message }] });
      if (!req.accountability?.user) return reject(403, '请登录');
      const id = req.params.id;
      if (!number(id) || !req.body || Array.isArray(req.body) || !req.is('application/json'))
        return reject(400, '道具参数无效');
      try {
        const result = await database.transaction(async trx => {
          const items = new services.ItemsService('item_master', {
            schema: req.schema, accountability: req.accountability, knex: trx
          });
          const current = await trx('item_master').select(fields).where({item_id:id}).forUpdate().first();
          await items.readOne(id, { fields });
          let data;
          try { data = checkedChanges(req.body, current); }
          catch (error) { return { status:400, message:error.message }; }
          if (!data) return { status:409, message:'道具已变更，请重新读取' };
          approved.add(trx);
          await items.updateOne(id, data);
          return { data:await items.readOne(id, req.sanitizedQuery) };
        });
        if (result.status) return reject(result.status, result.message);
        res.json(result);
      } catch (error) { next(error); }
    });
  });
}
