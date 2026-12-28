import {h,ref,onMounted,resolveComponent} from 'vue';
import {useApi} from '@directus/extensions-sdk';

const native = {stars:'星级',story_schedule:'剧情资料',
  item_master:'道具', skill_type_labels:'技能类型', skills:'技能', skill_effects:'技能效果',
  specials:'必杀', special_effects:'必杀效果'};
const operations = {chara_boost:'武将加成',login_rewards:'登录奖励',gift_campaigns:'礼包管理',draw_pool_config:'卡池管理',player_saves:'玩家管理'};

// Keep the existing module entry as navigation only. Content owns every editor.
const Studio={
  setup(){
    const api=useApi(),access=ref('guest'),bookmark=ref(null),error=ref('');
    onMounted(async()=>{
      try{
        access.value=(await api.get('/pazuani/access')).data.access;
        if(access.value==='guest'){error.value='此账号未获得游戏管理权限。';return;}
        const {data}=await api.get('/presets',{params:{fields:'id,bookmark,layout,collection,user,role',limit:-1}});
        bookmark.value=data.data.find(b=>b.collection==='character_models'&&b.layout==='pazuani-models'&&b.bookmark&&!b.user&&!b.role)?.id;
        if(!bookmark.value)error.value='未找到模型资源共享书签';
      }catch{error.value='读取管理入口失败，请刷新重试';}
    });
    return ()=>h(resolveComponent('private-view'),{title:'游戏管理'},{
      default:()=>{
        const link=resolveComponent('router-link');
        const group=(title,items)=>h('section',{style:'margin-bottom:28px'},[
          h('h2',{class:'type-title'},title),
          h('nav',{style:'display:flex;flex-wrap:wrap;gap:16px;margin-top:12px;color:var(--theme--primary)'},
            Object.entries(items).map(([key,label])=>h(link,{to:'/content/'+key},()=>label)))]);
        const model=bookmark.value?{['character_models?bookmark='+bookmark.value]:'模型资源'}:{};
        return h('div',{style:'padding:0 var(--content-padding,24px)'},[
          error.value&&h('p',{role:'alert'},error.value),
          access.value!=='guest'&&group('资料',native),
          access.value!=='guest'&&group(h(link,{to:'/content/characters'},()=>'武将图鉴'),{
            character_models:'武将模型',character_parameters:'武将属性',character_skills:'武将技能',...model}),
          access.value==='admin'&&group('运营',operations),
          h('a',{href:'/pazuani/catalog',target:'_blank',rel:'noopener'},'公开图鉴 ↗')]);
      }
    });
  }
};
export default { id:'pazuani',name:'游戏管理',icon:'sports_esports',routes:[{path:'',component:Studio}] };
