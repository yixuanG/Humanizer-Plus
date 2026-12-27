-- 共创网站的全部后台：两张表，三个函数。在 Supabase 的 SQL Editor 里整段运行，可以重复运行。
-- 网页拿到的是公开密钥，只能读列表、调用这三个函数，不能直接改表。

create table if not exists public.entries (
  id         bigint generated always as identity primary key,
  original   text not null unique,
  rewrite    text not null default '',
  reason     text not null default '',
  up         int  not null default 0,
  builtin    boolean not null default false,  -- 技能原来就有的例子，不参加收录
  hidden     boolean not null default false,  -- 维护者勾上就从网站消失
  created_at timestamptz not null default now()
);

-- 谁给哪句刷过牙。visitor 是浏览器里的随机编号，ip_hash 是加盐后的摘要，都不公开。
create table if not exists public.votes (
  entry_id   bigint not null references public.entries on delete cascade,
  visitor    uuid not null,
  ip_hash    text not null,
  created_at timestamptz not null default now(),
  primary key (entry_id, visitor)
);
-- 早先有过“踩”，后来取消了。
alter table public.entries drop column if exists down;
alter table public.votes drop column if exists value;
create index if not exists votes_ip on public.votes (ip_hash, created_at);

create schema if not exists private;
create table if not exists private.salt (value text not null);
insert into private.salt select gen_random_uuid()::text || gen_random_uuid()::text
  where not exists (select 1 from private.salt);
create table if not exists private.posts (ip_hash text not null, created_at timestamptz not null default now());
create index if not exists posts_ip on private.posts (ip_hash, created_at);
-- 哪句是哪个浏览器写的，只用来数有多少人，不公开。
alter table private.posts add column if not exists entry_id bigint references public.entries on delete set null;
alter table private.posts add column if not exists visitor uuid;

alter table public.entries enable row level security;
alter table public.votes enable row level security;
alter table private.salt enable row level security;
alter table private.posts enable row level security;
revoke all on public.entries, public.votes from anon, authenticated;
revoke all on schema private from public, anon, authenticated;
grant select on public.entries to anon;
drop policy if exists "公开可读" on public.entries;
create policy "公开可读" on public.entries for select to anon using (not hidden);

create or replace function private.caller() returns text
language sql stable security definer set search_path = '' as $$
  select encode(sha256(convert_to(s.value || coalesce(
    nullif(current_setting('request.headers', true), '')::json ->> 'cf-connecting-ip',
    split_part(nullif(current_setting('request.headers', true), '')::json ->> 'x-forwarded-for', ',', 1),
    ''), 'UTF8')), 'hex')
  from private.salt s limit 1
$$;

-- 防隐私泄露：认出联系方式、证件号和门牌地址，返回是哪一种，没有就返回空。认不出人名。
create or replace function private.leak(value text) returns text
language sql immutable set search_path = '' as $$
  select case
    when t ~* '[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+' then '邮箱'
    when d ~ '(^|[^0-9])[1-9][0-9]{5}(19|20)[0-9]{2}(0[1-9]|1[0-2])([0-2][0-9]|3[01])[0-9]{3}[0-9Xx]([^0-9]|$)' then '身份证号'
    when d ~ '(^|[^0-9])(86)?1[3-9][0-9]{9}([^0-9]|$)' then '手机号'
    when d ~ '(^|[^0-9])[0-9]{16,19}([^0-9]|$)' then '银行卡号'
    when t ~ '(^|[^0-9])0[0-9]{2,3}[- ]?[0-9]{7,8}([^0-9]|$)' then '电话号码'
    when t ~* '(微信|薇信|v信|wechat|weixin|vx|qq|扣扣)\s*(号|id)?\s*[:是]\s*[a-z0-9_-]{5,}'
      or t ~* '(微信|薇信|v信|wechat|weixin|vx|qq|扣扣)\s*(号|id)?\s*[a-z_-]*[0-9][a-z0-9_-]{4,}' then '微信号或 QQ 号'
    when t ~ '(路|街|巷|大道|胡同)\s*[0-9]+\s*(号|弄)'
      or t ~ '[0-9]+\s*(栋|幢|座|号楼|单元)\s*[0-9]+\s*(单元|室|号|层|楼)' then '住址'
  end
  from (select n as t, regexp_replace(n, '(?<=[0-9])[- ](?=[0-9])', '', 'g') as d
        from (select normalize(value, NFKC) as n) a) b
$$;

-- 去掉首尾空白，拦下链接、网页标签、看不见的字符和隐私信息。
create or replace function private.tidy(field text, value text, low int, high int) returns text
language plpgsql immutable set search_path = '' as $$
declare
  t text := btrim(regexp_replace(coalesce(value, ''), '\s+', ' ', 'g'));
  found text;
begin
  if t = '' then return t; end if;
  if char_length(t) < low or char_length(t) > high then
    raise exception '“%”要在 % 到 % 字之间', field, low, high using errcode = 'P0001';
  end if;
  if t ~* '(://|www\.|<\s*[/!?a-z]|\]\(|`)' then
    raise exception '“%”里不能放链接或代码', field using errcode = 'P0001';
  end if;
  if t ~ '[\u0001-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]' then
    raise exception '“%”里有看不见的字符，请手打一遍', field using errcode = 'P0001';
  end if;
  found := private.leak(t);
  if found is not null then
    raise exception '“%”里好像有%，去掉再发', field, found using errcode = 'P0001';
  end if;
  return t;
end $$;

drop function if exists public.submit_entry(text, text, text);
create or replace function public.submit_entry(p_original text, p_rewrite text, p_reason text, p_visitor uuid default null)
returns public.entries
language plpgsql security definer set search_path = '' as $$
declare
  v_original text := private.tidy('原句', p_original, 4, 200);
  v_rewrite  text := private.tidy('更自然的表达', p_rewrite, 2, 200);
  v_reason   text := private.tidy('哪里别扭', p_reason, 4, 200);
  v_ip       text := private.caller();
  v_row      public.entries;
begin
  if v_original = '' then raise exception '先写下原句' using errcode = 'P0001'; end if;
  if v_rewrite = '' and v_reason = '' then
    raise exception '“更自然的表达”和“哪里别扭”至少填一个' using errcode = 'P0001';
  end if;
  if exists (select 1 from public.entries where original = v_original) then
    raise exception '这句已经有人写过了' using errcode = 'P0001';
  end if;
  perform pg_advisory_xact_lock(hashtext(v_ip));
  if (select count(*) from private.posts where ip_hash = v_ip and created_at > now() - interval '1 hour') >= 10 then
    raise exception '发得太频繁了，过一会儿再试' using errcode = 'P0001';
  end if;
  insert into public.entries (original, rewrite, reason) values (v_original, v_rewrite, v_reason)
    returning * into v_row;
  insert into private.posts (ip_hash, entry_id, visitor) values (v_ip, v_row.id, p_visitor);
  return v_row;
exception when unique_violation then
  raise exception '这句已经有人写过了' using errcode = 'P0001';
end $$;

-- 刷牙。p_value：1 刷，0 取消。返回这一句最新的次数。
drop function if exists public.vote_entry(bigint, uuid, int);
create or replace function public.vote_entry(p_entry bigint, p_visitor uuid, p_value int)
returns table (up int)
language plpgsql security definer set search_path = '' as $$
declare v_ip text := private.caller();
begin
  if p_value not in (0, 1) or p_visitor is null then
    raise exception '参数不对' using errcode = 'P0001';
  end if;
  -- 锁住这一句，同时点的人排队，数目不会算错。
  perform 1 from public.entries e where e.id = p_entry and not e.hidden for update;
  if not found then raise exception '这句已经不在了' using errcode = 'P0001'; end if;

  if p_value = 0 then
    delete from public.votes v where v.entry_id = p_entry and v.visitor = p_visitor;
  elsif not exists (select 1 from public.votes v where v.entry_id = p_entry and v.visitor = p_visitor) then
    -- 换浏览器重复点：同一个网络对同一句最多算 3 个人，每小时最多点 120 次。
    if (select count(*) from public.votes v where v.entry_id = p_entry and v.ip_hash = v_ip) >= 3
      or (select count(*) from public.votes v where v.ip_hash = v_ip and v.created_at > now() - interval '1 hour') >= 120
    then
      raise exception '这个网络下刷牙的次数太多了，过一会儿再试' using errcode = 'P0001';
    end if;
    insert into public.votes (entry_id, visitor, ip_hash) values (p_entry, p_visitor, v_ip) on conflict do nothing;
  end if;

  return query update public.entries e
    set up = (select count(*) from public.votes v where v.entry_id = p_entry)
    where e.id = p_entry returning e.up;
end $$;

-- 多少人、多少条。人数只算写过句子的，同一个浏览器写几条都算一个人；条数是列表里的总数。
create or replace function public.site_stats() returns table (people int, sentences int)
language sql stable security definer set search_path = '' as $$
  select (count(distinct coalesce(p.visitor::text, p.ip_hash, '建站时')) filter (where not e.builtin))::int, count(*)::int
  from public.entries e left join private.posts p on p.entry_id = e.id
  where not e.hidden
$$;

revoke all on function public.submit_entry(text, text, text, uuid), public.vote_entry(bigint, uuid, int), public.site_stats() from public;
grant execute on function public.submit_entry(text, text, text, uuid), public.vote_entry(bigint, uuid, int), public.site_stats() to anon;
