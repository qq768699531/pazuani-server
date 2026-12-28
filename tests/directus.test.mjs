import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import extension, { allowed } from '../src/game/admin/directus/directus-extension-pazuani-endpoint/index.js';
import register, { abilityCommand, characterCommand, storyCommand, poolCommand, checkedChanges } from '../src/game/admin/directus/directus-extension-pazuani-hook/index.js';

test('Studio snapshots follow save-and-stay, including item zero', async () => {
  // Exercise the real field component with the form events observed in Studio 12.8.
  const hooks = registerHooks({
    resolve(name, context, next) {
      if (name === '@directus/extensions-sdk')
        return {shortCircuit:true,url:'data:text/javascript,export const useApi=()=>{}'};
      if (name !== 'vue') return next(name, context);
      const stub = `export const h=()=>{}, ref=()=>{}, onBeforeUnmount=()=>{}, resolveComponent=()=>{}, inject=()=>null;
        export let change;
        export function watch(values, callback) { change=callback; }`;
      return { shortCircuit:true, url:'data:text/javascript,'+encodeURIComponent(stub) };
    }
  });
  try {
    const {default:field} = await import('../src/game/admin/directus/directus-extension-pazuani-interface/index.js');
    const vue = await import('vue');
    const events = [];
    const props = {collection:'item_master', primaryKey:'0'};
    field.component.setup(props, {emit:(event, payload)=>events.push([event,payload])});
    const initial = {item_id:0,use_item_id:0,name:'A',txt:'',ctgry_id:0,icon_id:45};
    vue.change({});
    vue.change(initial);
    assert.equal(events.length, 0);
    const edited = {...initial,name:'B'};
    vue.change(edited,initial);
    const [event, original] = events[0];
    assert.equal(event,'setFieldValue');
    assert.equal(original.field,'_original');
    assert.equal(original.value.name,'A');
    const pending = {...edited,_original:original.value};
    vue.change(pending,edited);
    vue.change(edited,pending);
    vue.change({...edited,name:'C'},edited);
    assert.equal(events.length,2);
    assert.equal(events[1][1].value.name,'B');
  } finally {
    hooks.deregister();
  }
});

test('native item editing requires a complete original and protects identifiers', () => {
  const current = {use_item_id:0, name:'药', txt:'', ctgry_id:0, icon_id:45};
  const save = changes => checkedChanges({_original:current, ...changes},current);
  assert.equal(allowed('admin','POST','items'),false);
  assert.deepEqual(save({name:'药水',icon_id:'0'}), {name:'药水',icon_id:0});
  assert.equal(save({_original:{...current,name:'旧名'},txt:'新说明'}),null);
  assert.equal(save({_original:{name:'药'},txt:'新说明'}),null);
  for (const changes of [{}, {item_id:1}, {use_item_id:0}, {name:' '}, {name:'字'.repeat(129)},
    {txt:'x'.repeat(2049)}, {txt:'\0'}, {icon_id:-1}, {ctgry_id:2**31}, {icon_id:true}])
    assert.throws(()=>save(changes));
});

test('ability commands separate text, type metadata and shared effect changes', () => {
  const text = {name:'A', description:'B'};
  for (const [collection, route, kind] of [['skill_type_labels','skill-type','skillType'],
    ['skills','skills','skill'],['specials','specials','special']]) {
    assert.deepEqual(abilityCommand(collection,'0',{_original:text,name:'C'},text),
      {route,command:{kind,id:0,expected:text,name:'C',description:'B'}});
    assert.throws(()=>abilityCommand(collection,'0',{_original:text,effect_id:4},text));
    assert.equal(abilityCommand(collection,'0',{_original:text,name:'C'},{...text,name:'D'}),null);
  }
  const original = {id:4, em_cnat_red:0.375, em_cnattypeid:'56'};
  const patch = {_original:original, em_cnat_red:0.5};
  assert.deepEqual(abilityCommand('skill_effects','4',patch,original),
    {route:'skill-effect',command:{id:4,kind:'skill',expected:{em_cnat_red:0.375,em_cnattypeid:56},
      changes:{em_cnat_red:'0.5'}}});
  assert.equal(abilityCommand('skill_effects','4',patch,{...original,em_cnattypeid:7}),null);
  for (const route of ['skills','specials','skill-effect','special-effect','skill-type']) {
    assert.equal(allowed('admin','POST',route),false);
    assert.equal(allowed('editor','GET',route),false);
  }
});

test('character form preserves bigint text and requires a version', () => {
  const _original = 'a'.repeat(64);
  assert.equal(characterCommand('1',{name:'no version'}), null);
  for (const field of ['avatar','portrait','awake_avatar','awake_portrait','costume_avatar','costume_portrait'])
    assert.throws(()=>characterCommand('1',{_original,[field]:'other'}));
  for (const empty of ['',null])
    assert.deepEqual(characterCommand('1',{_original,awake_model_id:2,costume_model_id:empty}).command.changes,
      {awake_model_id:'2',costume_model_id:null});
  assert.throws(()=>characterCommand('1',{_original,em_hpmax:2**53}));
  assert.deepEqual(characterCommand('1',{_original,em_hpmax:'9007199254740993',grace_max:'',star_id:1}),
    {route:'characters',command:{id:1,expected:_original,
      changes:{em_hpmax:'9007199254740993',grace_max:null,star_id:'1'}}});
});

test('story revision zero survives the first edit and stale submissions require reload', () => {
  assert.equal(storyCommand('101',{payload:'no version'}),null);
  assert.deepEqual(storyCommand('101',{_original:'0',payload:'title'}),
    {route:'stories',command:{part:101,expected:'0',changes:{payload:'title'}}});
});

test('pool commands require a loaded version and normalize only supported fields', () => {
  const _original='a'.repeat(64);
  assert.equal(poolCommand('rare',{enabled:1}),null);
  for (const change of [{kind:'friend'},{enabled:2},{starts_at:'-1'},{switch_token:'x'}])
    assert.throws(()=>poolCommand('rare',{_original,...change}));
  assert.deepEqual(poolCommand('rare',{_original,starts_at:'',enabled:1,daily_free:'0'}),
    {route:'gacha-pools',command:{kind:'rare',expected:_original,changes:{starts_at:null,enabled:true,daily_free:0}}});
  for (const path of ['gacha-kinds','gacha-config','gacha-pools']) {
    assert.equal(allowed('admin','POST',path),false);
    assert.equal(allowed('editor','GET',path),false);
  }
  assert.equal(allowed('admin','GET','gacha-pools'),true);
});

test('default writes cannot bypass protected collection handlers', () => {
  const filters = {};
  register({init:()=>{},filter:(event,fn)=>{ filters[event]=fn; }},{});
  for (const table of ['stars','chara_boost','login_rewards','gift_campaigns','player_saves','draw_pool_config','story_schedule','characters','character_models','item_master','skills','skill_type_labels','specials','skill_effects','special_effects'])
    for (const action of ['create','update','delete'])
      assert.throws(()=>filters[table+'.items.'+action]({}, {}, {database:{}}), {status:403});
});

test('game access is enforced server-side even without Studio', () => {
  assert.equal(extension.id, 'pazuani');
  for(const role of ['guest', undefined]) {
    assert.equal(allowed(role,'GET','characters'),false);
    assert.equal(allowed(role,'POST','characters'),false);
  }
  for(const route of ['players','player','friends','gifts','login-rewards','chara-boost','player-state']) {
    assert.equal(allowed('editor','GET',route),false);
    assert.equal(allowed('editor','POST',route),false);
    assert.equal(allowed('admin','GET',route),true);
  }
  for(const route of ['characters','character-statistics','character-initial-values'])
    assert.equal(allowed('admin','POST',route),false);
  for(const route of ['stories']) {
    assert.equal(allowed('editor','GET',route),false);
    assert.equal(allowed('editor','POST',route),false);
  }
  for(const route of ['items','../players','characters/../player','%2Fplayer','private','users','/items']) {
    assert.equal(allowed('admin','GET',route),false);
  }
  for(const route of ['atlas','stars','stars/2','studio-versions','image-versions','resources/model/15/portrait']){
    assert.equal(allowed('guest','GET',route),false);
    assert.equal(allowed('editor','GET',route),true);
    assert.equal(allowed('admin','POST',route),false);
  }
  assert.equal(allowed('admin','DELETE','characters'),false);
  assert.equal(allowed('editor','GET','resources/model/15/avatar'),true);
  assert.equal(allowed('editor','POST','resources/model/15/avatar'),false);
});

test('character search finds both alternate models within the current card filter', () => {
  const filters = {};
  register({init:()=>{},filter:(event,fn)=>{ filters[event]=fn; }},{});
  const query = filters['character_models.items.query'];
  const scope = {model_id:{_lt:300000}};
  for (const [search, field] of [['305379','costume_model_id'],['305265','awake_model_id']]) {
    const result = query({search,filter:scope,limit:10});
    assert.deepEqual(result.filter._and[0],scope);
    assert.ok(result.filter._and[1]._or.some(term => term[field]?._eq === search));
    assert.equal(result.limit,10);
  }
});
