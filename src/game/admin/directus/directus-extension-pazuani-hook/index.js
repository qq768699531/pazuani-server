import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { request } from 'node:http';

const abilities = {
  skill_type_labels: ['skill-type', 'skillType'],
  skills: ['skills', 'skill'],
  specials: ['specials', 'special'],
  skill_effects: ['skill-effect', 'skill'],
  special_effects: ['special-effect', 'special']
};

export function abilityCommand(collection, id, body, current) {
  const [route, kind] = abilities[collection];
  const { _original, ...changes } = body;
  const effect = route.endsWith('-effect');
  const fields = effect ? Object.keys(current).filter(key => key.startsWith('em_')) : ['name','description'];
  if (!Object.keys(changes).length || Object.keys(changes).some(key => !fields.includes(key)))
    throw new Error('不能修改编号、效果关联或其他只读字段');
  if (!_original || fields.some(key => _original[key] == null ||
      String(_original[key]) !== String(current[key]))) return null;
  const expected = Object.fromEntries(fields.map(key => [key, effect ? Number(current[key]) : current[key]]));
  const command = {id:Number(id), kind, expected};
  if (effect) {
    for (const [key, value] of Object.entries(changes)) {
      if (!['number','string'].includes(typeof value)) throw new Error('效果参数必须是数字');
      changes[key] = String(value);
    }
    command.changes = changes;
  } else {
    Object.assign(command, expected, changes);
    if (kind === 'skillType' && command.description === null) command.description = '';
  }
  return {route, command};
}

// Python owns the write transaction, catalog validation and publication.
// Never let the generic Directus update execute a second write.
function gameRequest(env, req, {route, command}) {
  const read = name => readFileSync(join(env.PAZUANI_PRIVATE, name), 'utf8').replace(/^\uFEFF/, '').trim();
  const game = JSON.parse(read('listeners.json'));
  const key = read('wiki-gateway.key');
  if (game.bind !== '127.0.0.1' || key.length < 50) throw Error('Invalid gateway configuration');
  const origin = new URL(game.public_origin);
  return new Promise((resolve, reject) => {
    const body = command ? JSON.stringify(command) : undefined;
    const upstream = request({
      host:game.bind, port:game.port || 80, path:'/admin/api/'+route, method:command ? 'POST' : 'GET',
      signal:AbortSignal.timeout(55000),
      headers:{ Host:origin.host, Origin:origin.origin, 'Content-Type':'application/json',
        'Content-Length':Buffer.byteLength(body || ''), 'X-Pazuani-Gateway':key,
        'X-Forwarded-Proto':origin.protocol.slice(0,-1), 'X-Real-IP':req?.get('X-Real-IP') || '127.0.0.1' }
    }, response => {
      let raw = '';
      response.setEncoding('utf8');
      response.on('error',reject).on('data',chunk => { raw += chunk; }).on('end',() => {
        try {
          const result = JSON.parse(raw);
          if (response.statusCode === 200 && ((route==='gacha-kinds' && (result.kind || result.kinds)) ||
              (route==='gacha-pools' && result.deleted))) return resolve(result);
          if (response.statusCode === 200 && result.form_revision) return resolve(result);
          if (response.statusCode === 200 && result.character_versions) return resolve(null);
          if (response.statusCode === 400 && result.error) {
            const conflict = result.error.endsWith('changed since it was loaded') || result.error.startsWith('剧情已被其他操作更新');
            return resolve([conflict ? 409 : 400, conflict ? '资料已变更，请重新读取' : result.error]);
          }
          reject(Error('Game rejected the update'));
        } catch (error) { reject(error); }
      });
    });
    upstream.on('error',reject).end(body);
  });
}

const characterFields = {
  characters:['name','collection_no','star_id'],
  character_models:['model_id','awake_model_id','costume_model_id'],
  character_parameters:['attribute','grace_max','em_maxlv','cost','em_hpmini','em_hpmax','em_hprate',
    'em_atmini','em_atmax','em_atrate','em_remini','em_remax','em_rerate','em_defrate',
    'awake_lv','awake_cost','awake_hp_up','awake_atk_up','awake_rec_up'],
  character_skills:['skill_1','skill_2','skill_3','skill_4','em_geo','em_spattribute','em_spaticonid','em_spateffectid']
};

function characterDetail(collection, current, form) {
  const fields = ['id','name','collection_no','form_revision',...characterFields[collection]];
  if (collection === 'character_models')
    fields.push('avatar','portrait','awake_avatar','awake_portrait','costume_avatar','costume_portrait');
  if (collection === 'character_skills') fields.push('special_id');
  return Object.fromEntries(Object.entries({...current,...form}).filter(([key]) => fields.includes(key)));
}

export function characterCommand(collection, id, body) {
  const { _original, ...changes } = body;
  if (!revision(_original)) return null;
  if (!Object.keys(changes).length) throw Error('没有武将修改');
  for (const [field,value] of Object.entries(changes)) {
    if (!characterFields[collection].includes(field)) throw Error('不能修改其他武将表单或只读字段');
    if (['grace_max','costume_model_id'].includes(field) && (value === null || value === '')) changes[field] = null;
    else if (typeof value === 'number' && Number.isSafeInteger(value)) changes[field] = String(value);
    else if (typeof value !== 'string') throw Error('武将字段格式无效');
  }
  return {route:'characters',command:{id:Number(id),changes,expected:_original}};
}

export function storyCommand(id, body) {
  const { _original, ...changes } = body;
  if (typeof _original !== 'string' || !/^(0|[1-9][0-9]*)$/.test(_original)) return null;
  return {route:'stories',command:{part:Number(id),expected:_original,changes}};
}

// The physical payload is the immutable schedule. Project only its current
// title in Studio, including overrides, for list reads and quick search.
function registerSchedule(filter) {
  async function titles(database) {
    const edits = await database('story_edits').select('payload').where({id:1}).first();
    const {parts} = JSON.parse(edits.payload);
    const rows = await database('story_schedule').select('part_id','payload');
    return new Map(rows.map(row => [String(row.part_id),parts[row.part_id]?.name ??
      JSON.parse(row.payload).stage_info.stage_name]));
  }
  filter('story_schedule.items.read',async (rows,meta,{database}) => {
    if (!rows.some(row => Object.hasOwn(row,'payload'))) return rows;
    const names = await titles(database);
    return rows.map(row => Object.hasOwn(row,'payload') ?
      {...row,payload:names.get(String(row.part_id)) ?? JSON.parse(row.payload).stage_info.stage_name} : row);
  });
  filter('story_schedule.items.query',async (query,meta,{database}) => {
    if (!query.search) return query;
    const {search,...rest} = query;
    const term = search.toLowerCase();
    const ids = [...await titles(database)].filter(([id,name]) =>
      id.includes(term) || name.toLowerCase().includes(term)).map(([id])=>id);
    const match = {part_id:{_in:ids}};
    return {...rest,filter:rest.filter ? {_and:[rest.filter,match]} : match};
  });
}

// Directus rejects no-data fields in SQL projections. The read hook supplies
// the two identity labels in one lookup for the whole page.
function identityProjection(query, schema, collection) {
  // Expand the default wildcard before Directus treats Studio aliases as SQL columns.
  if (schema && (!query.fields || query.fields.includes('*'))) {
    const columns = Object.keys(schema.collections[collection].fields);
    query = {...query, fields:(query.fields ?? ['*']).flatMap(key => key === '*' ? columns : key)};
  }
  if (!query.fields) return query;
  const fields = query.fields.filter(field => field !== 'name' && field !== 'collection_no');
  if (fields.length === query.fields.length) return query;
  if (!fields.includes('id') && !fields.includes('*')) fields.push('id');
  return {...query, fields};
}

function registerAbilities({init, filter}, {services, env}) {
  registerSchedule(filter);
  // Native cards ask for file metadata. Resolve through the model collection
  // under the same permissions, without duplicating an avatar column on characters.
  const cardFields = Symbol('catalog avatar');
  filter('characters.items.read', async (rows, {query}, {schema,accountability}) => {
    if (!query[cardFields] || !rows.length) return rows;
    const ids = rows.map(r => r.id);
    const models = new services.ItemsService('character_models', {schema,accountability});
    const images = await models.readByQuery({
      fields:['id', ...query[cardFields]],filter:{id:{_in:ids}},limit:ids.length
    });
    const byId = new Map(images.map(row=>[String(row.id),row.avatar]));
    return rows.map(row=>({...row,avatar:byId.get(String(row.id))}));
  });
  for (const collection of ['character_models','character_parameters','character_skills']) {
    filter(collection+'.items.read', async (rows,meta,{database}) => {
      const ids = rows.map(row=>row.id).filter(id=>id != null);
      if (!ids.length) return rows;
      const identities = await database('characters').select('id','name','collection_no').whereIn('id',ids);
      const byId = new Map(identities.map(({id,...identity})=>[String(id),identity]));
      return rows.map(row=>({...row,...byId.get(String(row.id))}));
    });
  }
  for (const collection of ['characters','character_parameters','character_skills']) {
    filter(collection+'.items.query', async (query,meta,{database,schema}) => {
      if (collection !== 'characters') query = identityProjection(query, schema, collection);
      else if (query.fields) {
        const images = query.fields.filter(field=>/^avatar\.(id|modified_on|type|filename_disk|storage)$/.test(field));
        if (images.length) {
          const fields = query.fields.filter(field=>!images.includes(field));
          if (!fields.includes('id')) fields.push('id');
          query = {...query,fields,[cardFields]:images};
        }
      }
      if (!query.search) return query;
      const {search,...rest} = query;
      const rows = database('characters').select('id').whereRaw('LOCATE(LOWER(?), LOWER(name)) > 0',[search]);
      if (/^[0-9]{1,10}$/.test(search)) rows.orWhere('id',search).orWhere('collection_no',search);
      const match = {id:{_in:(await rows).map(row=>row.id)}};
      return {...rest,filter:rest.filter ? {_and:[rest.filter,match]} : match};
    });
  }
  filter('character_models.items.query', (query,meta,{schema} = {}) => {
    query = identityProjection(query, schema, 'character_models');
    if (!query.search) return query;
    const {search, ...rest} = query;
    const choices = [{identity:{name:{_icontains:search}}}];
    if (/^[0-9]{1,10}$/.test(search))
      choices.push({id:{_eq:search}},{model_id:{_eq:search}},{awake_model_id:{_eq:search}},
        {costume_model_id:{_eq:search}},{identity:{collection_no:{_eq:search}}});
    const match = {_or:choices};
    return {...rest,filter:rest.filter ? {_and:[rest.filter,match]} : match};
  });
  for (const collection of [...Object.keys(abilities), ...Object.keys(characterFields), 'story_schedule']) {
    for (const action of ['create','update','delete']) {
      filter(collection+'.items.'+action, () => {
        throw Object.assign(Error('请通过单条资料表单编辑'), {name:'DirectusError',code:'FORBIDDEN',status:403});
      });
    }
    init('routes.before', ({app}) => {
      const story = collection === 'story_schedule';
      const character = Object.hasOwn(characterFields,collection);
      const path = '/items/'+collection+'/:id';
      async function handle(req,res,next) {
        const write = req.method === 'PATCH';
        const reject = (status,message) => res.status(status).json({errors:[{message}]});
        const actor = req.accountability;
        if (!actor?.user || (!actor.admin && !(actor.role && [env.PAZUANI_EDITOR_ROLE,env.PAZUANI_MANAGER_ROLE].includes(actor.role)))
            || (write && req.get('Origin') !== new URL(env.PUBLIC_URL).origin)) return reject(403,'需要游戏资料编辑权限');
        const id = req.params.id;
        if (!number(id) || (write && (!req.is('application/json') || !req.body || Array.isArray(req.body))))
          return reject(400,'资料参数无效');
        try {
          const options = {accountability:actor, schema:req.schema};
          const items = new services.ItemsService(collection,options);
          let current = await items.readOne(id);
          const respond = async () => {
            const data = await gameRequest(env,req,{route:(story ? 'story-form/' : 'character-form/')+id});
            if (!data.form_revision) return reject(400,'无法读取资料');
            const detail = character ? characterDetail(collection,current,data) : {...current,...data};
            res.set('Cache-Control','private, no-store').json({data:detail});
          };
          if (!write) return await respond();
          const permissions = await new services.PermissionsService(options).getItemPermissions(collection,id);
          if (!permissions.update.access) return reject(403,'无更新权限');
          let operation;
          try { operation = story ? storyCommand(id,req.body) : character ? characterCommand(collection,id,req.body) : abilityCommand(collection,id,req.body,current); }
          catch (error) { return reject(400,error.message); }
          if (!operation) return reject(409,'资料已变更，请重新读取');
          let failure;
          try { failure = await gameRequest(env,req,operation); }
          catch { return reject(502,'游戏服务未确认保存，请刷新后核对'); }
          if (story && failure?.form_revision) return res.json({data:{...current,...failure}});
          if (failure) return reject(...failure);
          if (character) {
            current = await items.readOne(id);
            return await respond();
          }
          res.json({data:await items.readOne(id,req.sanitizedQuery)});
        } catch (error) { next(error); }
      }
      if (character || story) app.get(path, handle);
      app.patch(path, handle);
    });
  }
}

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

const pools = 'draw_pool_config';
const revision = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);

export function poolCommand(kind, body) {
  const {_original,...changes} = body;
  if (!revision(_original)) return null;
  if (!Object.keys(changes).length) throw Error('没有卡池修改');
  for (const [key, value] of Object.entries(changes)) {
    if (['title','description','entries'].includes(key)) continue;
    if (['enabled','confirm_switch'].includes(key)) {
      if (![true,false,0,1,'0','1'].includes(value)) throw Error('开关无效');
      changes[key] = [true,1,'1'].includes(value);
    } else if (['starts_at','ends_at'].includes(key) && (value === null || value === '')) {
      changes[key] = null;
    } else if (['starts_at','ends_at','daily_free','price','stock'].includes(key) && number(value)) {
      changes[key] = Number(value);
    } else throw Error('请检查卡池字段和整数范围');
  }
  return {route:'gacha-pools', command:{kind,expected:_original,changes}};
}

function registerPools({init,filter},{services,env,database}) {
  // The stored switch alone cannot represent expired or unavailable pools.
  filter(pools+'.items.read',async rows=>{
    if (!rows.some(row=>Object.hasOwn(row,'enabled') && row.kind)) return rows;
    const {kinds}=await gameRequest(env,null,{route:'gacha-kinds'});
    const active=new Map(kinds.map(pool=>[pool.kind,Number(pool.enabled)]));
    return rows.map(row=>Object.hasOwn(row,'enabled') && active.has(row.kind)
      ? {...row,enabled:active.get(row.kind)} : row);
  });
  for (const action of ['create','update','delete'])
    filter(pools+'.items.'+action, () => {
      throw Object.assign(Error('卡池仅允许单条操作'),{name:'DirectusError',code:'FORBIDDEN',status:403});
    });
  init('routes.before',({app}) => {
    const path = '/items/'+pools;
    async function handle(req,res,next) {
      const reject = (status,message) => res.status(status).json({errors:[{message}]});
      const actor = req.accountability, kind = req.params.id;
      const create = req.method === 'POST', remove = req.method === 'DELETE';
      if (!actor?.user || !(actor.admin || (actor.role && actor.role === env.PAZUANI_MANAGER_ROLE)) ||
          (req.method !== 'GET' && req.get('Origin') !== new URL(env.PUBLIC_URL).origin))
        return reject(403,'需要游戏管理员权限');
      if (!create && !/^[a-z0-9_]{1,96}$/.test(kind)) return reject(400,'卡池入口无效');
      if ((create || req.method === 'PATCH') && (!req.is('application/json') || !req.body || Array.isArray(req.body)))
        return reject(400,'仅支持单个卡池');
      const options = {accountability:actor,schema:req.schema};
      const items = new services.ItemsService(pools,options);
      try {
        let op;
        if (create) {
          // Only the dedicated manager policy grants unrestricted pool creation.
          if (!actor.admin && !await database('directus_access as a')
            .join('directus_permissions as p','p.policy','a.policy')
            .where({'a.role':actor.role,'p.collection':pools,'p.action':'create','p.fields':'*'}).first())
            return reject(403,'无新建权限');
          const {kind,title,...rest}=req.body;
          if (typeof kind !== 'string' || typeof title !== 'string' ||
              Object.keys(rest).some(k=>k!=='enabled' || ![0,'0',false].includes(rest[k])))
            return reject(400,'请仅填写入口与名称，新建后再配置名单');
          op={route:'gacha-kinds',command:{kind,title}};
        } else {
          await items.readOne(kind,{fields:['kind']});
          if (req.method==='GET') op={route:'pool-form/'+kind};
          else {
            const perm = await new services.PermissionsService(options).getItemPermissions(pools,kind);
            if (!perm[remove?'delete':'update'].access) return reject(403,'无操作权限');
            if (remove) {
              const expected=req.get('X-Pazuani-Revision');
              if (!revision(expected)) return reject(409,'请从最新卡池表单确认删除');
              op={route:'gacha-pools',command:{kind,expected,delete:true}};
            } else {
              try { op=poolCommand(kind,req.body); }
              catch(error){ return reject(400,error.message); }
              if (!op) return reject(409,'请重新打开卡池');
            }
          }
        }
        let result;
        try { result=await gameRequest(env,req,op); }
        catch { return reject(502,'游戏服务未确认操作，请刷新核对'); }
        if (Array.isArray(result)) return reject(...result);
        if (remove) return res.status(204).end();
        if (create) result=await items.readOne(result.kind);
        else result.enabled=result.enabled?1:0;
        res.set('Cache-Control','private, no-store').json({data:result});
      } catch(error) { next(error); }
    }
    app.post(path,handle);
    app.get(path+'/:id',handle);
    app.patch(path+'/:id',handle);
    app.delete(path+'/:id',handle);
  });
}

export default function register(events, context) {
  registerAbilities(events, context);
  registerPools(events, context);
  for (const action of ['create','update','delete'])
    events.filter('stars.items.'+action, () => {
      throw Object.assign(Error('星级映射只读，请在武将资料中选择星级'),{name:'DirectusError',code:'FORBIDDEN',status:403});
    });
  // A single row cannot carry the version or invariants of an entire publication.
  for (const collection of ['chara_boost','login_rewards','gift_campaigns'])
    for (const action of ['create','update','delete'])
      events.filter(collection+'.items.'+action, () => {
        throw Object.assign(Error('请切换到运营表单整组保存'),{name:'DirectusError',code:'FORBIDDEN',status:403});
      });
  // Saves are game-owned. Even Studio administrators must use versioned commands.
  for (const action of ['create','update','delete'])
    events.filter('player_saves.items.'+action, () => {
      throw Object.assign(Error('存档只读，请使用玩家分栏中的业务表单'),
        {name:'DirectusError',code:'FORBIDDEN',status:403});
    });
  events.init('routes.before',({app})=>{
    app.use('/items/player_saves',(req,res,next)=>{
      res.set('Cache-Control','private, no-store');
      next();
    });
  });
  const { init, filter } = events;
  const { database, services } = context;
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
