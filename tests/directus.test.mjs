import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import extension, { allowed } from '../src/admin/directus/directus-extension-pazuani-endpoint/index.js';
import register, { abilityCommand, characterCommand, storyCommand, poolCommand, itemCommand } from '../src/admin/directus/directus-extension-pazuani-hook/index.js';

const characters = {
  characters:'武将图鉴', character_models:'武将模型', character_parameters:'武将属性', character_skills:'武将技能'
};

async function studio(t) {
  // Exercise the real field component with the form events observed in Studio 12.8.
  const hooks = registerHooks({
    resolve(name, context, next) {
      if (name === '@directus/extensions-sdk')
        return {shortCircuit:true,url:'data:text/javascript,'+encodeURIComponent(`
          export const api={}, useApi=()=>api, useStores=()=>({useFieldsStore:()=>({
            getField:(table,key)=>table==='draw_pool_config' && key==='kind'
              ? {meta:{options:{choices:[{value:'stepup',text:'独立特赏'}]}}} : undefined
          })});`)};
      if (name !== 'vue') return next(name, context);
      const stub = `export const h=(tag,props,children)=>({tag,props,children:children??props}),
          ref=value=>({value}), resolveComponent=name=>name, values=ref({}), inject=()=>values,
          computed=fn=>({get value(){return fn()}}),
          getCurrentInstance=()=>({proxy:{$router:{beforeEach(fn){guard=fn;return ()=>{guard=null}}}}});
        export let change, mount, unmount, guard;
        export const onMounted=fn=>{mount=fn}, onBeforeUnmount=fn=>{unmount=fn};
        export function watch(values, callback) { change=callback; }`;
      return { shortCircuit:true, url:'data:text/javascript,'+encodeURIComponent(stub) };
    }
  });
  t.after(()=>hooks.deregister());
  const {default:field} = await import('../src/admin/directus/directus-extension-pazuani-interface/index.js');
  const {api} = await import('@directus/extensions-sdk');
  return {field,api,vue:await import('vue')};
}

test('Studio snapshots follow save-and-stay, including item zero', async t => {
    const {field,vue}=await studio(t);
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
});

function links(node) {
  if (!node || typeof node!=='object') return [];
  if (Array.isArray(node)) return node.flatMap(links);
  if (node.tag==='router-link') return [[node.props.to,node.children()]];
  return links(node.children);
}

function nodes(node){
  if(Array.isArray(node))return node.flatMap(nodes);
  return node?.tag?[node,...nodes(node.children)]:[];
}

test('management routes mount editors only for managers, not Content links',async t=>{
  const {api,vue}=await studio(t);
  const {default:module}=await import('../src/admin/directus/directus-extension-pazuani-module/index.js');
  const pages={'':'玩家操作',players:'存档管理',pools:'卡池管理',login:'登录奖励',gifts:'礼包管理',boost:'武将加成'};
  for(const [path,title] of Object.entries(pages)){
    const route=module.routes.find(r=>r.path===path);
    assert.ok(route,title);
    for(const access of ['guest','editor','admin']){
      api.get=async()=>({data:{access}});
      const render=route.component.setup();
      await vue.mount();
      const body=render().children.default();
      const editors=nodes(body).filter(n=>n.tag?.setup);
      if(access!=='admin'){
        assert.deepEqual(links(body),[]);
        assert.equal(editors.length,0);
      }else{
        assert.deepEqual(links(body),Object.entries(pages).map(([p,label])=>[p?'/pazuani/'+p:'/pazuani',label]));
        if(path)assert.equal(editors.length,1);
      }
    }
  }
});

test('Studio keeps player actions out of the editor view and exposes no table directory',async t=>{
  const {api,vue}=await studio(t);
  const requests=[];
  api.get=async path=>{requests.push(path);return {data:{access:'editor'}};};
  const {default:module}=await import('../src/admin/directus/directus-extension-pazuani-module/index.js');
  const render=module.routes[0].component.setup();
  await vue.mount();
  assert.deepEqual(requests,['/pazuani/access']);
  const body=render().children.default();
  assert.deepEqual(links(body),[]);
  assert.doesNotMatch(JSON.stringify(body),/公开图鉴|赠送道具|官方发信|\/content\//);
});

async function panel(t,path,handlers){
  const {api,vue}=await studio(t);
  globalThis.window={addEventListener(){},removeEventListener(){}};
  globalThis.confirm=()=>false;
  t.after(()=>{vue.unmount();delete globalThis.window;delete globalThis.confirm;});
  api.get=async()=>({data:{access:'admin'}});
  const {default:module}=await import('../src/admin/directus/directus-extension-pazuani-module/index.js');
  const page=module.routes.find(r=>r.path===path).component.setup();
  await vue.mount();
  const editor=nodes(page().children.default()).find(n=>n.tag?.setup);
  Object.assign(api,handlers);
  const render=editor.tag.setup(editor.props);
  await vue.mount();
  const find=(tag,text)=>nodes(render()).find(n=>n.tag===tag && (!text || String(n.children).includes(text)));
  return {vue,render,find,click:text=>find('button',text).props.onClick()};
}

test('store changes are saved before leaving and a conflict keeps the same player open',async t=>{
  let done;
  const {click,find,vue}=await panel(t,'players',{
    get:async path=>({data:path.endsWith('/players')?
      {page:1,total:1,page_size:30,players:[{user_id:'123',character_id:1}]}:
      {home:{revision:'v1',values:{display_name:'原名'}}}}),
    post:(path,body)=>{
      assert.equal(path,'/pazuani/api/player-section');
      assert.deepEqual(body,{user_id:'123',section:'home',expected:'v1',changes:{display_name:'新名'}});
      return new Promise((_,reject)=>{done=()=>reject({response:{data:{error:'存档冲突'}}});});
    }
  });
  await click('123');
  find('v-form').props['onUpdate:modelValue']({display_name:'新名'});
  const leaving=vue.guard();
  assert.equal(find('fieldset').props.disabled,true);
  done();
  assert.equal(await leaving,false);
  assert.equal(find('h2').children,'123');
  assert.equal(find('v-form').props.modelValue.display_name,'新名');
  assert.ok(find('span','存档冲突'));
});

test('schedule pages load the right groups and retain staged edits on conflict',async t=>{
  for(const [page,route] of [['login','login-rewards'],['boost','chara-boost'],['gifts','gifts']]){
    await t.test(page,async sub=>{
      const {click,find,vue}=await panel(sub,page,{
        get:async(path,{params})=>{
          assert.equal(path,'/pazuani/api/'+route);
          return {data:{revision:'v2',month:params.month,rows:[],materials:[],characters:[{name:'松',id:1}]}};
        },
        post:async(path,body)=>{
          assert.equal(path,'/pazuani/api/'+route);
          assert.equal(body.expected,'v2');
          assert.ok(body.rows.length);
          throw {response:{data:{error:'版本冲突'}}};
        }
      });
      click({login:'配置全月',boost:'+ 松',gifts:'+ 全员礼包'}[page]);
      assert.equal(vue.guard(),false);
      await click('保存修改');
      assert.ok(find('span','版本冲突'));
      assert.equal(find('button','保存修改').props.disabled,false);
      assert.equal(vue.guard(),false);
    });
  }
});

test('pool editor sends a single versioned roster edit and deletes with the refreshed version',async t=>{
  const calls=[],base='/pazuani/pools',kind='stepup6';
  const pool={kind,title:'春',description:'春季',enabled:0,entries:[],form_revision:'old'};
  const {vue,click,find,render}=await panel(t,'pools',{
    get:async path=>({data:{data:path===base?[pool]:pool}}),
    post:async(path,data)=>{calls.push([path,data]);return {data:{data:{kind}}};},
    patch:async(path,data)=>{calls.push([path,data]);return {data:{data:{...pool,entries:data.entries,form_revision:'new'}}};},
    delete:async(path,opts)=>{calls.push([path,opts]);}
  });
  click('新建卡池');
  nodes(render()).filter(n=>n.tag==='select')[1].props.onChange({target:{value:'stepup'}});
  find('input').props.onInput({target:{value:'春'}});
  await click('创建卡池');
  const entries=[{id:5,weight:9}];
  nodes(render()).find(n=>n.tag?.setup).props.onChange({field:'entries',value:entries});
  assert.equal(vue.guard(),false);
  assert.equal(find('button','删除卡池').props.disabled,true);
  await click('保存修改');
  assert.equal(vue.guard(),true);
  globalThis.confirm=()=>true;
  await click('删除卡池');
  assert.deepEqual(calls,[[base,{kind:'stepup',title:'春'}],[base+'/'+kind,{entries,_original:'old'}],
    [base+'/'+kind,{headers:{'X-Pazuani-Revision':'new'}}]]);
});

test('manager reviews one recipient and cannot resubmit an in-flight or stale gift',async t=>{
  const {api,vue}=await studio(t);
  const player={user_id:'42',name:'青松',character_id:1};
  api.get=async(path,{params}={})=>{
    if(path==='/pazuani/access')return {data:{access:'admin'}};
    if(path==='/pazuani/api/operator-players'){
      assert.deepEqual(params,{search:'青松'});
      return {data:{players:[player,{...player,user_id:'43'}]}};
    }
    assert.equal(path,'/pazuani/api/player-operation');
    assert.deepEqual(params,{id:'42'});
    return {data:{...player,revision:'v1',items:[{id:25,name:'铜钥匙',quantity:1}]}};
  };
  const calls=[];
  let reject;
  api.post=(path,data)=>new Promise((_,fail)=>{calls.push([path,data]);reject=fail;});
  const {default:module}=await import('../src/admin/directus/directus-extension-pazuani-module/index.js');
  const render=module.routes[0].component.setup();
  await vue.mount();
  const body=()=>render().children.default();
  const find=(tag,text)=>nodes(body()).find(n=>n.tag===tag && (!text || String(n.children).includes(text)));
  const click=text=>find('button',text).props.onClick();
  const fill=(tag,value)=>find(tag).props.onInput({target:{value}});
  fill('input','青松');
  await find('form').props.onSubmit({preventDefault(){}});
  await click('玩家 ID 42');
  click('赠送道具');
  fill('select','25');
  fill('input','2');
  click('核对变更');
  assert.match(find('pre').children,/铜钥匙 #25 × 2.*\n.*1 → 3/);
  assert.doesNotMatch(JSON.stringify(body()),/玩家 ID 43|\/content\/|公开图鉴/);
  click('返回修改');
  assert.equal(calls.length,0);
  click('核对变更');
  const submit=find('button','确认提交').props.onClick;
  const pending=submit();
  await submit();
  assert.deepEqual(calls,[['/pazuani/api/player-operation',
    {action:'gift',user_id:'42',expected:'v1',item_id:25,amount:2}]]);
  reject({response:{status:409,data:{error:'玩家已变更'}}});
  await pending;
  await submit();
  assert.equal(calls.length,1);
  assert.equal(find('p','玩家已变更').props.role,'alert');
  assert.equal(find('button','确认提交'),undefined);
});

test('all four forms identify the same character and submit its last saved revision',async t=>{
  const {field,vue,api}=await studio(t);
  const edits={characters:'star_id',character_models:'awake_model_id',character_parameters:'em_hpmax',character_skills:'skill_2'};
  for(const [collection,key] of Object.entries(edits)){
    const events=[];
    const render=field.component.setup({collection,primaryKey:'37',value:37},
      {emit:(name,event)=>events.push(event)});
    const initial={id:37,name:'武士',collection_no:'4013',[key]:'1',form_revision:'a'.repeat(64)};
    vue.values.value=initial;
    vue.change(initial);
    const edited={...initial,[key]:'2'};
    vue.change(edited,initial);
    assert.deepEqual(events,[{field:'_original',value:initial.form_revision}]);
    const pending={...edited,_original:initial.form_revision};
    vue.change(pending,edited);
    const saved={...edited,form_revision:'b'.repeat(64)};
    vue.change(saved,pending);
    vue.change({...saved,[key]:'3'},saved);
    assert.deepEqual(events[1],{field:'_original',value:saved.form_revision});
    const view=render();
    assert.match(JSON.stringify(view),/4013.*武士/);
    assert.deepEqual(links(view),Object.entries(characters).filter(([table])=>table!==collection)
      .map(([table,label])=>['/content/'+table+'/37',label]));
    const avatar=view.children.find(node=>typeof node?.tag?.setup==='function');
    api.get=async path=>{
      assert.equal(path,'/pazuani/api/characters/37/avatar');
      return {data:new Blob(['image'])};
    };
    const picture=avatar.tag.setup(avatar.props);
    await vue.mount();
    assert.match(picture().props.src,/^blob:/);
    vue.unmount();
  }
});

test('switching forms for the same ID starts with a clean snapshot',async t=>{
  const {field,vue}=await studio(t);
  const events=[];
  const props={collection:'characters',primaryKey:'37',value:37};
  field.component.setup(props,{emit:(name,event)=>events.push(event)});
  const identity={id:37,form_revision:'a'.repeat(64),name:'武士',collection_no:'4013'};
  vue.change({...identity,star_id:'2'});
  props.collection='character_skills';
  const skills={...identity,skill_1:'12'};
  vue.change(skills);
  assert.deepEqual(events,[]);
  vue.change({...skills,skill_1:'17'},skills);
  assert.deepEqual(events,[{field:'_original',value:identity.form_revision}]);
});

test('the shared model resource layout opens the model editor using the character ID',async t=>{
  await studio(t);
  const {default:layout}=await import('../src/admin/directus/directus-extension-pazuani-models/index.js');
  const model={id:304707,images:[],characters:[],links:[{id:37,name:'武士',usage:'觉醒模型',playable:true}]};
  const render=layout.component.setup({page:1,total:1,size:24,images:{},rows:[model],selected:model});
  assert.deepEqual(links(render()),[['/content/character_models/37','武士 #37 · 觉醒模型']]);
  assert.equal(allowed('editor','GET','characters/37/avatar'),true);
});

test('native item editing requires a complete original and protects identifiers', () => {
  const current = {use_item_id:0, name:'药', txt:'', ctgry_id:0, icon_id:45};
  const save = changes => itemCommand('0',{_original:current, ...changes},current);
  assert.equal(allowed('admin','POST','items'),false);
  assert.deepEqual(save({name:'药水',icon_id:'0'}), {route:'items',
    command:{item_id:0, expected:current, values:{...current,name:'药水',icon_id:0}}});
  assert.equal(save({_original:{...current,name:'旧名'},txt:'新说明'}),null);
  assert.equal(save({_original:{name:'药'},txt:'新说明'}),null);
  for (const changes of [{}, {item_id:1}, {use_item_id:0}, {icon_id:-1}, {ctgry_id:2**31}, {icon_id:true}])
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
  const save=(table,body)=>characterCommand(table,'1',{_original,...body});
  assert.equal(characterCommand('characters','1',{name:'no version'}), null);
  assert.deepEqual(save('characters',{name:'新名',star_id:1}).command.changes,{name:'新名',star_id:'1'});
  assert.deepEqual(save('character_skills',{skill_2:2,em_geo:3}).command.changes,{skill_2:'2',em_geo:'3'});
  for(const [table,field] of [['characters','model_id'],['character_models','name'],
    ['character_parameters','skill_1'],['character_skills','special_id']])
    assert.throws(()=>save(table,{[field]:1}));
  for (const field of ['avatar','portrait','awake_avatar','awake_portrait','costume_avatar','costume_portrait'])
    assert.throws(()=>save('character_models',{[field]:'other'}));
  for (const empty of ['',null])
    assert.deepEqual(save('character_models',{awake_model_id:2,costume_model_id:empty}).command.changes,
      {awake_model_id:'2',costume_model_id:null});
  assert.throws(()=>save('character_parameters',{em_hpmax:2**53}));
  assert.deepEqual(save('character_parameters',{em_hpmax:'9007199254740993',grace_max:'',attribute:1}),
    {route:'characters',command:{id:1,expected:_original,
      changes:{em_hpmax:'9007199254740993',grace_max:null,attribute:'1'}}});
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

test('Content uses record layouts without changing unrelated preferences or exposing pool CRUD',()=>{
  const filters={};
  register({init:()=>{},filter:(name,fn)=>{filters[name]=fn;}},{});
  const presets=[{layout:'pazuani-players'},{layout:'pazuani-operations'},{layout:'cards'}];
  assert.deepEqual(filters['presets.read'](presets).map(p=>p.layout),['tabular','tabular','cards']);
  assert.equal(presets[0].layout,'pazuani-players');
  const rows=filters['collections.read']([{collection:'draw_pool_config',hidden:false},
    {collection:'player_saves',translations:[{translation:'玩家管理'}]},{collection:'characters',hidden:false}]);
  assert.equal(rows[0].hidden,true);
  assert.equal(rows[1].translations[0].translation,'玩家存档');
  assert.equal(rows[2].hidden,false);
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
  for(const route of ['players','player','friends','gifts','login-rewards','chara-boost','player-state','operator-players','player-operation']) {
    assert.equal(allowed('editor','GET',route),false);
    assert.equal(allowed('editor','POST',route),false);
    assert.equal(allowed('admin','GET',route),true);
  }
  assert.equal(allowed('admin','POST','player-operation'),true);
  assert.equal(allowed('admin','POST','operator-players'),false);
  assert.equal(allowed('admin','GET','public-catalog'),false);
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
