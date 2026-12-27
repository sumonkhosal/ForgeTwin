'use strict';
function forgeTwinHomeInit(){
 const search=document.getElementById('hubSearch');search?.addEventListener('click',()=>document.querySelector('.ft50-rail-foot button')?.click());
 const nav=window.ForgeTwinNavigation;
 const list=document.getElementById('hubRecents');
 if(!nav||!list)return;
 const entries=nav.recent().filter(path=>path!=='/home').slice(0,5).map(path=>nav.items.find(item=>item.path===path)).filter(Boolean);
 if(!entries.length){const p=document.createElement('p');p.className='hub-no-recent';p.textContent='Your recently opened workspaces will appear here. Start with one of the example plants above.';list.append(p);return;}
 for(const item of entries){const a=document.createElement('a');a.href=item.path;a.className='hub-recent';const icon=document.createElement('span');icon.textContent=item.icon;const text=document.createElement('span');const n=document.createElement('strong');n.textContent=item.name;const d=document.createElement('small');d.textContent=item.group;const arrow=document.createElement('span');arrow.className='hub-rec-arrow';arrow.textContent='↗';text.append(n,d);a.append(icon,text,arrow);list.append(a);}
}

if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',forgeTwinHomeInit);else forgeTwinHomeInit();
