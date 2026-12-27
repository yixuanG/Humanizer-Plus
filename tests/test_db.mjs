// 在真的 Postgres（PGlite）上测 db/ 里的表、函数和权限。运行：npm i --no-save @electric-sql/pglite@0.6.4 && node tests/test_db.mjs

import { PGlite } from "@electric-sql/pglite"; import { readFileSync } from "fs"; import { randomUUID as id } from "crypto";
const R=new URL("../db/", import.meta.url); const db=new PGlite();
await db.exec("create role anon; create role authenticated;");
for (let i=0;i<2;i++) { await db.exec(readFileSync(new URL("schema.sql",R),"utf8")); await db.exec(readFileSync(new URL("seed.sql",R),"utf8")); }
let fail=0; const ok=(n,c,x="")=>{ if(!c) fail++; console.log(c?"ok  ":"FAIL",n,x); };
const as=async(ip,sql,args=[])=>{ await db.exec("reset role"); await db.query("select set_config('request.headers',$1,false)",[JSON.stringify({"cf-connecting-ip":ip})]); await db.exec("set role anon"); try { return (await db.query(sql,args)).rows; } catch(e){ return e.message; } finally { await db.exec("reset role"); } };
const submit=(ip,...a)=>as(ip,"select * from public.submit_entry($1,$2,$3)",a), vote=(ip,e,v,n)=>as(ip,"select * from public.vote_entry($1,$2,$3)",[e,v,n]);
const list=await as("1","select * from public.entries order by id"); ok("重复建表和初始句子不翻倍",list.length===15,list.length); const first=(await as("1","select * from public.site_stats()"))[0]; ok("自带的例子不算人数，条数是总数",first.people===1&&first.sentences===15,JSON.stringify(first));
for (const [n,q] of Object.entries({"不能直接插入":"insert into public.entries(original) values('绕过去的一句')","不能改票数":"update public.entries set up=99","不能读投票表":"select * from public.votes","不能读盐":"select * from private.salt","不能删":"delete from public.entries","不能调内部函数":"select private.caller()"})) { const r=await as("1",q); ok(n,typeof r==="string"&&/permission denied/.test(r),r); }
const r=await submit("2","  这不是更新，\n而是一场革命 ","这次更新改了三处",""); ok("投稿并整理空白",r[0]?.original==="这不是更新， 而是一场革命",JSON.stringify(r));
ok("重复被拦",/已经有人/.test(await submit("2","这不是更新， 而是一场革命","x改法","")));
ok("只写理由也行",(await submit("2","赋能千行百业的抓手","","全是空词")).length===1);
ok("两样都不写被拦",/至少填一个/.test(await submit("2","随便写的一句话","","")));
for (const bad of ["看 https://a.cn 这个","<img src=x onerror=1>","藏了\u200b字符在里面","反向\u202e文字","`rm -rf`","短","长".repeat(201)]) { const m=await submit("3",bad,"改法改法",""); ok("拦下 "+JSON.stringify(bad).slice(0,24),typeof m==="string",m); }
ok("正常标点放行",(await submit("3","A/B 两版差在哪？5 < 6，“真的”——对吧…","这样写",""))[0]?.id>0);
let last; for(let i=0;i<12;i++) last=await submit("9","刷屏用的句子第"+i+"条","改法",""); ok("每小时最多 10 条",/太频繁/.test(last),last);
const stats=async()=>(await as("1","select * from public.site_stats()"))[0]; const s0=await stats();
const wrote=(ip,who,t)=>as(ip,"select * from public.submit_entry($1,$2,$3,$4)",[t,"改法","",who]); const me=id();
await wrote("21",me,"同一个人写的第一条"); await wrote("22",me,"同一个人换了网络写的第二条"); let s1=await stats(); ok("同一个浏览器写两条算一个人",s1.people===s0.people+1&&s1.sentences===s0.sentences+2,JSON.stringify([s0,s1]));
await wrote("21",id(),"同一个网络的另一个人写的"); s1=await stats(); ok("同一网络换个浏览器算另一个人",s1.people===s0.people+2);
await db.exec("update public.entries set hidden=true where original='同一个网络的另一个人写的'"); s1=await stats(); ok("隐藏的不算人数条数",s1.people===s0.people+1&&s1.sentences===s0.sentences+2); ok("看不到谁写的",/permission denied/.test(await as("1","select * from private.posts")));
for (const [t,w] of Object.entries({"有事打 138-0013-8000 找我":"手机号","电话是+86 13800138000":"手机号","１３８００１３８０００ 全角也算":"手机号","发到 li.lei@example.com 吧":"邮箱","身份证 11010519491231002X":"身份证号","卡号 6222 0212 3456 7890 123":"银行卡号","座机 010-62345678":"电话号码","加微信 abc_12345 聊":"微信号","微信号：lileihello":"微信号","QQ 123456789":"QQ 号","住在建国路88号":"住址","在 3栋2单元 502室":"住址"}))
  for (const [k,args] of [["原句",[t,"改法改法",""]],["哪里别扭",["防隐私测试用的句子"+t.length,"",t]]]) { const m=await submit("40",...args); ok(`拦下${k}里的${w}：${t}`,typeof m==="string"&&m.includes(w)&&m.includes(k),JSON.stringify(m)); }
let n=0; for (const t of ["这个思路在3号会上讨论过","一路走到3楼才发现走错了","2026年12月27日发布的版本","预算1380万，占比13.8%","微信里发给我就行","wechat official account 怎么写","订单量从 12000 涨到 138000","第 3 单元讲的是比喻","他加了微信就没下文了","版本号 1.0.12 已经发出"]) { const m=await submit("5"+(n++),t,"改法改法",""); ok("正常句子放行："+t,Array.isArray(m),JSON.stringify(m)); }
const a=id(), e=1; let v=await vote("5",e,a,1); ok("刷牙",v[0]?.up===1,JSON.stringify(v)); v=await vote("5",e,a,1); ok("同一人再点不加",v[0].up===1); v=await vote("5",e,a,0); ok("取消",v[0].up===0); ok("不能再踩",/参数/.test(await vote("5",e,a,-1)));
for(let i=0;i<3;i++) await vote("6",e,id(),1); ok("同一网络第 4 个人被拦",/太多/.test(await vote("6",e,id(),1))); ok("别的网络照常",(await vote("7",e,id(),1))[0].up===4);
ok("乱填数值被拦",/参数/.test(await vote("7",e,id(),50))); await db.exec("update public.entries set hidden=true where id=2"); ok("隐藏后看不到",(await as("1","select 1 from public.entries where id=2")).length===0); ok("隐藏后不能点",/不在/.test(await vote("7",2,id(),1)));
const w=(await db.query("select ip_hash from public.votes limit 1")).rows[0].ip_hash; ok("只存摘要",w.length===64);
console.log(fail?fail+" 项失败":"全部通过"); process.exit(fail?1:0);
