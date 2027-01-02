import {h,ref,onMounted,onBeforeUnmount,getCurrentInstance,resolveComponent} from 'vue';
import {useApi} from '@directus/extensions-sdk';
import Players from './players.js';
import Schedule from './operations.js';
import Pools from './pools.js';

const pages=[
  {path:'',group:'玩家服务',title:'玩家操作'},
  {path:'players',group:'玩家服务',title:'存档管理',panel:Players},
  {path:'pools',group:'抽卡运营',title:'卡池管理',panel:Pools},
  {path:'login',group:'活动配置',title:'登录奖励',panel:Schedule,source:'login_rewards'},
  {path:'gifts',group:'活动配置',title:'礼包管理',panel:Schedule,source:'gift_campaigns'},
  {path:'boost',group:'活动配置',title:'武将加成',panel:Schedule,source:'chara_boost'}
];

function navigation(current){
  const link=resolveComponent('router-link');
  return h('nav',{'aria-label':'游戏管理',style:'display:flex;flex-wrap:wrap;gap:18px;padding:0 var(--content-padding,24px) 20px'},
    [...new Set(pages.map(p=>p.group))].map(group=>h('section',null,[
      h('small',{style:'color:var(--theme--foreground-subdued)'},group),
      h('div',{style:'display:flex;gap:14px;margin-top:6px'},pages.filter(p=>p.group===group).map(p=>
        h(link,{to:p.path?'/pazuani/'+p.path:'/pazuani',style:p===current?'color:var(--theme--primary);font-weight:600':''},()=>p.title)))
    ])));
}

const actions={mail:'官方发信',gift:'赠送道具',rename:'修改昵称'};
const endpoint='/pazuani/api/player-operation';
const identity=p=>`${p.name || '未设置昵称'} · 玩家 ID ${p.user_id} · 初始武将 #${p.character_id}`;
const css=`
.pz-desk{max-width:920px;padding:0 var(--content-padding,24px) 48px;overflow-wrap:anywhere}
.pz-desk section{padding:22px;border:1px solid var(--theme--border-color);border-radius:12px;margin-bottom:16px}
.pz-desk h2{font-size:18px;font-weight:600;margin-bottom:12px}
.pz-desk nav,.pz-desk form{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px 0}
.pz-desk label{display:block;margin:14px 0}
.pz-desk :is(input,select,textarea,button){border:1px solid var(--theme--border-color);border-radius:7px;padding:10px 14px;color:inherit;background:var(--theme--background);max-width:100%}
.pz-desk :is(input,textarea,select){display:block;width:100%;margin-top:6px}
.pz-desk form input{flex:1;min-width:165px;margin:0}
.pz-desk button{cursor:pointer;font-weight:600}
.pz-desk button:hover,.pz-desk button[aria-pressed=true]{color:var(--theme--primary);border-color:currentColor}
.pz-desk .primary{background:var(--theme--primary);color:var(--theme--primary-foreground,#fff)}
.pz-desk button:disabled{opacity:.45;cursor:not-allowed}
.pz-desk .match{display:block;margin:8px 0;text-align:left;width:100%}
.pz-desk [role=alert]{color:var(--theme--danger)}
.pz-desk [role=status]{color:var(--theme--primary)}
.pz-desk pre{white-space:pre-wrap;font:inherit;margin:16px 0}
`;

function studio(page){
    const api=useApi(),access=ref(null),busy=ref(false),error=ref(''),notice=ref('');
    const query=ref(''),results=ref(null),player=ref(null),action=ref('mail'),draft=ref({}),review=ref(null);
    const discard=()=>!Object.values(draft.value).some(Boolean)||confirm('放弃未提交的玩家操作？');
    if(!page.panel){
      const leave=getCurrentInstance().proxy.$router.beforeEach(()=>!busy.value&&discard());
      onBeforeUnmount(leave);
    }
    function reset(key){
      action.value=key;
      draft.value={};
      review.value=null;
    }
    async function run(work,writing=false){
      if(busy.value)return;
      busy.value=true;
      error.value=notice.value='';
      try{await work();}
      catch(e){
        const status=e.response?.status;
        error.value=writing && (!status || status>=500)
          ? '结果未确认，请先核对玩家状态，勿重复提交。'
          : e.response?.data?.error || '操作失败，请确认权限和网络连接。';
      }finally{busy.value=false;}
    }
    onMounted(()=>run(async()=>{
      access.value=(await api.get('/pazuani/access')).data.access;
    }));
    function search(event){
      event.preventDefault();
      if(!query.value.trim())return;
      return run(async()=>{
        results.value=player.value=null;
        reset('mail');
        results.value=(await api.get('/pazuani/api/operator-players',{params:{search:query.value}})).data;
      });
    }
    function select(row){
      return run(async()=>{
        const {data}=await api.get(endpoint,{params:{id:row.user_id}});
        results.value=null;
        if(data.user_id!==row.user_id || data.name!==row.name || data.character_id!==row.character_id){
          error.value='玩家资料已变化，请重新查找。';
          return;
        }
        player.value=data;
        reset('mail');
      });
    }
    function prepare(){
      const p=player.value,d=draft.value;
      const base={user_id:p.user_id,expected:p.revision,action:action.value};
      error.value='';
      if(action.value==='mail'){
        if(!d.subject?.trim() || !d.body?.trim()){error.value='请填写主题和正文。';return;}
        review.value={payload:{...base,subject:d.subject,body:d.body},text:`主题：${d.subject}\n正文：${d.body}\n无附件`};
      }else if(action.value==='gift'){
        const item=p.items.find(i=>String(i.id)===d.item),amount=Number(d.amount);
        if(!item || !Number.isInteger(amount) || amount<=0 || item.quantity+amount>2147483647){
          error.value='请选择道具，输入正整数且到账后不得超过持有上限。';return;
        }
        review.value={payload:{...base,item_id:item.id,amount},
          text:`${item.name} #${item.id} × ${amount}\n直接到账，不发邮件。持有量 ${item.quantity} → ${item.quantity+amount}`};
      }else{
        if(!d.name?.trim() || d.name===p.name){error.value='请输入不同的新昵称。';return;}
        review.value={payload:{...base,name:d.name},text:`账号与游戏昵称将同步修改为：${d.name}`};
      }
    }
    function submit(){
      if(!review.value)return;
      return run(async()=>{
        const {payload}=review.value,who=identity(player.value);
        try{
          const {data}=await api.post(endpoint,payload);
          const feedback={mail:'官方邮件已发送',gift:`道具已到账，现持有 ${data.quantity}`,rename:`昵称已改为 ${data.name}`};
          notice.value=`${who} ｜ ${feedback[payload.action]}`;
        }finally{
          player.value=null;
          reset('mail');
        }
      },true);
    }
    const button=(label,onClick,props={})=>h('button',{type:'button',onClick,disabled:busy.value,...props},label);
    const field=(label,key,attrs={},tag='input',options=[])=>h('label',null,[label,
      h(tag,{...attrs,value:draft.value[key]??'',disabled:busy.value,
        onInput:e=>{draft.value[key]=e.target.value;}},options)]);
    function operations(p){
      const key=action.value;
      return h('section',null,[
        h('h2',null,identity(p)),
        p.account_name && p.account_name!==p.name && h('p',null,`账号昵称：${p.account_name}`),
        review.value ? h('div',null,[
          h('strong',null,`请确认：仅对以上玩家执行「${actions[key]}」`),
          h('pre',null,review.value.text),
          h('nav',null,[button('返回修改',()=>{review.value=null;}),button('确认提交',submit,{class:'primary'})])
        ]) : h('div',null,[
          h('nav',null,Object.entries(actions).map(([id,title])=>button(title,()=>{if(id!==key&&discard()){error.value='';reset(id);}},
            {'aria-pressed':key===id}))),
          key==='mail' ? [field('邮件主题','subject',{maxlength:100}),field('正文（纯文本，无附件）','body',{maxlength:4000,rows:5},'textarea')]
          : key==='gift' ? [field('道具','item',{},'select',[h('option',{value:''},'请选择道具'),
            ...p.items.map(i=>h('option',{value:String(i.id)},`${i.name} #${i.id} · 持有 ${i.quantity}`))]),
            field('赠送数量（直接到账）','amount',{type:'number',min:1,step:1})]
          : p.can_rename ? field('新昵称','name') : h('p',null,'账号或首页尚未初始化，暂不可改名。'),
          button('核对变更',prepare,{class:'primary',disabled:busy.value || (key==='rename' && !p.can_rename)})
        ])
      ]);
    }
    function desk(){return h('div',{class:'pz-desk'},[
      h('style',null,css),
        h('section',null,[h('h2',null,'选择一名玩家'),
          player.value ? button('更换玩家',()=>{if(discard()){player.value=null;reset('mail');error.value='';}})
          : h('form',{onSubmit:search},[
            h('input',{'aria-label':'昵称或玩家 ID',placeholder:'输入昵称或完整玩家 ID',value:query.value,disabled:busy.value,
              onInput:e=>{query.value=e.target.value;results.value=null;}}),
            h('button',{class:'primary',type:'submit',disabled:busy.value || !query.value.trim()},'查找玩家')]),
          results.value && !results.value.players.length && h('p',null,'没有匹配的玩家'),
          results.value?.players.map(row=>button(identity(row),()=>select(row),{class:'match'})),
          results.value?.more && h('p',null,'仅显示前 20 人，请输入更完整的昵称或玩家 ID。')]),
        player.value && operations(player.value),
      error.value && h('p',{role:'alert'},error.value),
      h('p',{role:'status'},busy.value?'处理中…':notice.value)
    ]);}
    return ()=>h(resolveComponent('private-view'),{title:'游戏管理 · '+page.title},{default:()=>
      access.value==='admin' ? [navigation(page),page.panel?h(page.panel,page.source?{source:page.source}:{}):desk()]
        : h('p',{role:'status'},error.value || (busy.value?'读取权限中…':access.value==='editor'
          ?'此账号仅可编辑资料，请从内容区进入。':'此账号没有游戏管理权限。'))});
}
export default {id:'pazuani',name:'游戏管理',icon:'sports_esports',
  routes:pages.map(page=>({path:page.path,component:{setup:()=>studio(page)}}))};
