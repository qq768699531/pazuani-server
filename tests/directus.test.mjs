import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import extension, { allowed } from '../src/game/admin/directus/directus-extension-pazuani-endpoint/index.js';
import register, { checkedChanges } from '../src/game/admin/directus/directus-extension-pazuani-hook/index.js';

test('Studio snapshots follow save-and-stay, including item zero', async () => {
  // Exercise the real field component with the form events observed in Studio 12.8.
  const hooks = registerHooks({
    resolve(name, context, next) {
      if (name !== 'vue') return next(name, context);
      const stub = `export const h=()=>{}, inject=()=>null;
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

test('default item writes cannot bypass the locked update', () => {
  const filters = {};
  register({init:()=>{},filter:(event,fn)=>{ filters[event]=fn; }},{});
  for (const action of ['create','update','delete'])
    assert.throws(()=>filters['item_master.items.'+action]({}, {}, {database:{}}), {status:403});
});

test('game access is enforced server-side even without Studio', () => {
  assert.equal(extension.id, 'pazuani');
  for(const role of ['guest', undefined]) {
    assert.equal(allowed(role,'GET','characters'),false);
    assert.equal(allowed(role,'POST','characters'),false);
  }
  for(const route of ['players','player','friends','gifts','gacha-config','chara-boost','player-state']) {
    assert.equal(allowed('editor','GET',route),false);
    assert.equal(allowed('editor','POST',route),false);
    assert.equal(allowed('admin','GET',route),true);
  }
  for(const route of ['characters','skills','specials','stories']) {
    assert.equal(allowed('editor','GET',route),true);
    assert.equal(allowed('editor','POST',route),true);
  }
  for(const route of ['items','../players','characters/../player','%2Fplayer','private','users','/items']) {
    assert.equal(allowed('admin','GET',route),false);
  }
  assert.equal(allowed('admin','DELETE','characters'),false);
  assert.equal(allowed('editor','GET','resources/model/15/avatar'),true);
  assert.equal(allowed('editor','POST','resources/model/15/avatar'),false);
});
