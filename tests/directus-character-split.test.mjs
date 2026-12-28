import assert from 'node:assert/strict';
import test from 'node:test';
import {createServer} from 'node:http';
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import register, {characterCommand} from '../src/game/admin/directus/directus-extension-pazuani-hook/index.js';

const tables = ['characters', 'character_models', 'character_parameters', 'character_skills'];
const token = '1'.repeat(64);

test('each character patch accepts only the editable fields of its own form', () => {
  const fields = [
    ['name', 'collection_no', 'star_id'],
    ['model_id', 'awake_model_id', 'costume_model_id'],
    ['attribute', 'grace_max', 'em_maxlv', 'cost', 'em_hpmini', 'em_hpmax', 'em_hprate',
      'em_atmini', 'em_atmax', 'em_atrate', 'em_remini', 'em_remax', 'em_rerate', 'em_defrate',
      'awake_lv', 'awake_cost', 'awake_hp_up', 'awake_atk_up', 'awake_rec_up'],
    ['skill_1', 'skill_2', 'skill_3', 'skill_4', 'em_geo', 'em_spattribute', 'em_spaticonid', 'em_spateffectid']
  ];
  for (const [index, table] of tables.entries()) {
    const command = changes => characterCommand(table,'12',{_original:token,...changes});
    for (const key of fields[index]) assert.deepEqual(command({[key]:'1'}).command.changes, {[key]:'1'});
    const denied = ['id','avatar','portrait','form_revision','special_id','awake_lv_max','em_attribute',
      'identity','em_hpnow','unlisted', ...fields.flat().filter(k => !fields[index].includes(k))];
    for (const key of denied) assert.throws(() => command({[fields[index][0]]:'1',[key]:'2'}), Error, table+'.'+key);
  }
});

function studio(context = {}) {
  const filters = {}, routes = {};
  const app = {use() {}};
  for (const method of ['get', 'patch', 'post', 'delete'])
    app[method] = (path, handler) => { routes[method + ' ' + path] = handler; };
  register({
    filter(name, handler) { filters[name] = handler; },
    init(name, start) { if (name === 'routes.before') start({app}); }
  }, context);
  return {filters, routes};
}

async function gateway(t) {
  const dir = mkdtempSync(join(tmpdir(), 'character-form-'));
  const form = {name:'雷電', collection_no:'1150', star_id:'7', model_id:'1227', em_hpmax:'9007199254740993',
    skill_1:'3', form_revision:token};
  const server = createServer(async (req,res) => {
    if (req.method === 'GET' && req.url === '/admin/api/character-form/12') return res.end(JSON.stringify(form));
    if (req.method !== 'POST' || req.url !== '/admin/api/characters') return res.writeHead(404).end();
    let body = '';
    for await (const chunk of req) body += chunk;
    const {id,changes,expected} = JSON.parse(body);
    if (id !== 12 || expected !== form.form_revision)
      return res.writeHead(400).end(JSON.stringify({error:'character changed since it was loaded'}));
    Object.assign(form, changes, {form_revision:'2'.repeat(64)});
    res.end(JSON.stringify({character_versions:{}}));
  });
  t.after(() => {server.close(); rmSync(dir,{recursive:true});});
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const origin = 'https://studio.test';
  writeFileSync(join(dir,'listeners.json'),JSON.stringify({bind:'127.0.0.1',public_origin:origin,port:server.address().port}));
  writeFileSync(join(dir,'wiki-gateway.key'),'x'.repeat(64));
  const {routes} = studio({env:{PAZUANI_PRIVATE:dir,PUBLIC_URL:origin}, services:{
    ItemsService:class {
      constructor(collection) {this.collection = collection;}
      async readOne() {
        return {id:12,...({character_models:{portrait:'file'},character_parameters:{em_hpnow:8},
          character_skills:{special_id:4}}[this.collection])};
      }
    },
    PermissionsService:class { async getItemPermissions() {return {update:{access:true}};} }
  }});
  return async (table,body) => {
    const method = body ? 'PATCH' : 'GET';
    const handler = routes[method.toLowerCase()+' /items/'+table+'/:id'];
    const req = {method,body,params:{id:'12'},accountability:{user:'u',admin:true},
      get:key => key === 'Origin' ? origin : undefined,is:() => true};
    const res = {code:200,set(){return this;},status(value){this.code=value;return this;},json(value){this.body=value;}};
    await handler(req,res,error=>{ throw error; });
    return res;
  };
}

test('each detail shows its own game fields plus identity and the common revision', async t => {
  const read = await gateway(t);
  const detail = [{star_id:'7'}, {model_id:'1227',portrait:'file'}, {em_hpmax:'9007199254740993'},
    {skill_1:'3',special_id:4}];
  for (const [index, table] of tables.entries()) {
    assert.deepEqual((await read(table)).body.data,
      {id:12,name:'雷電',collection_no:'1150',form_revision:token,...detail[index]});
  }
});

test('a skill change invalidates an earlier identity form, and cross-form edits never reach the game', async t => {
  const submit = await gateway(t);
  assert.equal((await submit('character_models',{_original:token,skill_1:12})).code,400);
  const saved = await submit('character_skills',{_original:token,skill_1:9});
  assert.equal(saved.body.data.skill_1,'9');
  assert.equal(saved.body.data.form_revision,'2'.repeat(64));
  assert.equal((await submit('characters',{_original:token,name:'new'})).code,409);
  assert.equal((await submit('characters')).body.data.name,'雷電');
});

test('subtables join names and catalogue numbers in one read without changing aggregates', async () => {
  const {filters} = studio();
  const database = table => {
    assert.equal(table,'characters');
    return {select(){return this;},whereIn(column,ids){
      assert.equal(column,'id');
      assert.deepEqual(ids,[12,13]);
      return [{id:13,name:'半蔵',collection_no:8},{id:12,name:'雷電',collection_no:1150}];
    }};
  };
  for (const table of tables.slice(1)) {
    const read = filters[table+'.items.read'];
    assert.deepEqual(await read([{id:12},{id:13}],{}, {database}),
      [{id:12,name:'雷電',collection_no:1150},{id:13,name:'半蔵',collection_no:8}]);
    assert.deepEqual(await read([{count:2}],{}, {database}),[{count:2}]);
  }
});

test('identity, parameters and skills search keep preset exclusions and resolve name, number and ID', async () => {
  const {filters} = studio();
  const scope = {id:{_nin:[300001]}};
  const database = table => {
    assert.equal(table,'characters');
    return {
      select(){return this;},
      whereRaw(sql, [term]) { this.term=term; this.keys=[]; return this; },
      orWhere(key,value) {this.keys.push([key,value]); return this;},
      then(resolve) {
        const rows = [{id:12,name:'最強力士・雷電',collection_no:1150}];
        resolve(rows.filter(r=>r.name.includes(this.term)||this.keys.some(([k,v])=>String(r[k])===v)));
      }
    };
  };
  for (const table of ['characters','character_parameters','character_skills']) {
    const query = filters[table+'.items.query'];
    for (const search of ['雷電','1150','12','不存在']) {
      const result = await query({search,filter:scope,limit:10},{},{database});
      assert.deepEqual(result,{limit:10,filter:{_and:[scope,{id:{_in:search==='不存在'?[]:[12]}}]}});
    }
  }
});

test('lists project identity aliases after fetching physical fields from Directus', async () => {
  const {filters} = studio();
  for (const table of tables) {
    const query = filters[table+'.items.query'];
    if (table === 'character_parameters' || table === 'character_skills') {
      const schema = {collections:{[table]:{fields:{id:{},cost:{},name:{},collection_no:{}}}}};
      for (const args of [{}, {fields:['*']}]) {
        assert.deepEqual((await query(args, {}, {schema})).fields,['id','cost']);
      }
    }
    const fields = ['id','name','collection_no'];
    const result = await query({fields}, {}, {});
    assert.deepEqual(result.fields, table === 'characters' ? fields : ['id']);
  }
});

test('all four character collections forbid generic creates, updates and deletes', () => {
  const {filters} = studio();
  for (const table of tables) {
    for (const action of ['create', 'update', 'delete']) {
      const event = table + '.items.' + action;
      assert.throws(() => filters[event]({}), {status:403}, event);
    }
  }
});

test('catalog cards resolve the current avatar by character id with the reader permissions', async () => {
  const actor = {user:'editor'};
  let calls = 0;
  class ItemsService {
    constructor(collection, options) {
      assert.equal(collection,'character_models');
      assert.equal(options.accountability,actor);
    }
    async readByQuery(query) {
      calls++;
      assert.deepEqual(query.filter.id._in,[12,19]);
      assert.deepEqual(query.fields,['id','avatar.id','avatar.type']);
      return [{id:'19',avatar:{id:'second'}},{id:'12',avatar:{id:'first'}}];
    }
  }
  const {filters}=studio({services:{ItemsService}});
  const ctx={accountability:actor};
  const query=await filters['characters.items.query']({fields:['id','name','avatar.id','avatar.type']},{},ctx);
  assert.deepEqual(query.fields,['id','name']);
  const rows=[{id:12},{id:19}];
  const result=await filters['characters.items.read'](rows,{query},ctx);
  assert.deepEqual(result.map(r=>r.avatar.id),['first','second']);
  assert.deepEqual(await filters['characters.items.read'](rows,{query:{fields:['id']}},ctx),rows);
  assert.equal(calls,1);
});
