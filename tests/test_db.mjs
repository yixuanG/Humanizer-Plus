// 在真的 Postgres（PGlite）上测 db/ 里的表、函数和权限。运行：npm i --no-save @electric-sql/pglite@0.6.4 && node tests/test_db.mjs

import { PGlite } from "@electric-sql/pglite"; import { readFileSync } from "fs"; import { randomUUID as id } from "crypto";
const R=new URL("../db/", import.meta.url); const db=new PGlite();
await db.exec("create role anon; create role authenticated;");
for (let i=0;i<2;i++) { await db.exec(readFileSync(new URL("schema.sql",R),"utf8")); await db.exec(readFileSync(new URL("seed.sql",R),"utf8")); }
let fail=0; const ok=(n,c,x="")=>{ if(!c) fail++; console.log(c?"ok  ":"FAIL",n,x); };
const as=async(ip,sql,args=[])=>{ await db.exec("reset role"); await db.query("select set_config('request.headers',$1,false)",[JSON.stringify({"cf-connecting-ip":ip})]); await db.exec("set role anon"); try { return (await db.query(sql,args)).rows; } catch(e){ return e.message; } finally { await db.exec("reset role"); } };
const submit=(ip,...a)=>as(ip,"select * from public.submit_entry($1,$2,$3)",a), vote=(ip,e,v,n)=>as(ip,"select * from public.vote_entry($1,$2,$3)",[e,v,n]);
const list=await as("1","select * from public.entries order by id"); ok("重复建表和初始句子不翻倍",list.length===15,list.length);
for (const [n,q] of Object.entries({"不能直接插入":"insert into public.entries(original) values('绕过去的一句')","不能改票数":"update public.entries set up=99","不能读投票表":"select * from public.votes","不能读盐":"select * from private.salt","不能删":"delete from public.entries","不能调内部函数":"select private.caller()"})) { const r=await as("1",q); ok(n,typeof r==="string"&&/permission denied/.test(r),r); }
const r=await submit("2","  这不是更新，\n而是一场革命 ","这次更新改了三处",""); ok("投稿并整理空白",r[0]?.original==="这不是更新， 而是一场革命",JSON.stringify(r));
ok("重复被拦",/已经有人/.test(await submit("2","这不是更新， 而是一场革命","x改法","")));
ok("只写理由也行",(await submit("2","赋能千行百业的抓手","","全是空词")).length===1);
ok("两样都不写被拦",/写一下怎么改/.test(await submit("2","随便写的一句话","","")));
for (const bad of ["看 https://a.cn 这个","<img src=x onerror=1>","藏了\u200b字符在里面","反向\u202e文字","`rm -rf`","短","长".repeat(201)]) { const m=await submit("3",bad,"改法改法",""); ok("拦下 "+JSON.stringify(bad).slice(0,24),typeof m==="string",m); }
ok("正常标点放行",(await submit("3","A/B 两版差在哪？5 < 6，“真的”——对吧…","这样写",""))[0]?.id>0);
let last; for(let i=0;i<12;i++) last=await submit("9","刷屏用的句子第"+i+"条","改法",""); ok("每小时最多 10 条",/太快/.test(last),last);
const a=id(), e=1; let v=await vote("5",e,a,1); ok("赞",v[0]?.up===1&&v[0]?.down===0); v=await vote("5",e,a,1); ok("同一人再点不加",v[0].up===1); v=await vote("5",e,a,-1); ok("改成踩",v[0].up===0&&v[0].down===1); v=await vote("5",e,a,0); ok("取消",v[0].up===0&&v[0].down===0);
for(let i=0;i<3;i++) await vote("6",e,id(),1); ok("同一网络第 4 个人被拦",/太多/.test(await vote("6",e,id(),1))); ok("别的网络照常",(await vote("7",e,id(),1))[0].up===4);
ok("乱填数值被拦",/参数/.test(await vote("7",e,id(),50))); await db.exec("update public.entries set hidden=true where id=2"); ok("隐藏后看不到",(await as("1","select 1 from public.entries where id=2")).length===0); ok("隐藏后不能点",/不在/.test(await vote("7",2,id(),1)));
const w=(await db.query("select ip_hash from public.votes limit 1")).rows[0].ip_hash; ok("只存摘要",w.length===64);
console.log(fail?fail+" 项失败":"全部通过"); process.exit(fail?1:0);
