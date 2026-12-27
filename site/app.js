const $ = (id) => document.getElementById(id);
const form = $("form");
let site, entries = [], sort = "hot", mine = new Set();

/* ---------- 浏览器里只记两样：随机编号，和自己点过什么 ---------- */

const store = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* 无痕模式存不了，不影响使用 */ } },
};
const visitor = store.get("visitor", null) ?? crypto.randomUUID();
store.set("visitor", visitor);
const votes = store.get("votes", {});

/* ---------- 后台 ---------- */

async function api(path, body) {
  let response;
  try {
    response = await fetch(`${site.api.url}/rest/v1/${path}`, {
      method: body ? "POST" : "GET",
      headers: { apikey: site.api.key, ...(body && { "Content-Type": "application/json" }) },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout?.(15000),
    });
  } catch {
    throw new Error("连不上服务器，检查一下网络再试");
  }
  const data = await response.json().catch(() => null);
  // P0001 是数据库函数自己给的提示，可以直接给人看；其他报错不可以。
  if (!response.ok) throw new Error(data?.code === "P0001" ? data.message : "没有成功，过一会儿再试");
  return Array.isArray(data) || !body ? data : [data];
}

/* ---------- 列表 ---------- */

/** 内容一律当文字放进页面，不会被当成网页代码。 */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function arrow(entry, value, label) {
  const button = el("button", { type: "button", class: value > 0 ? "up" : "down", "aria-label": label, title: label,
    "aria-pressed": String(votes[entry.id] === value) });
  button.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="${value > 0
    ? "M10 3 17 11H13V17H7V11H3Z" : "M10 17 3 9H7V3H13V9H17Z"}"/></svg>`;
  button.addEventListener("click", () => vote(entry, value));
  return button;
}

const score = (entry) => entry.up - entry.down;

function row(entry) {
  const original = el("div", { class: "c1" }, entry.original);
  if (site.accepted.includes(entry.id)) original.append(" ", el("span", { class: "tag" }, "已收录"));
  return el("li", { class: `row${mine.has(entry.id) ? " fresh" : ""}`, "data-id": entry.id },
    el("div", { class: "vote" }, arrow(entry, 1, "赞"), el("span", { title: `${entry.up} 赞，${entry.down} 踩` }, String(score(entry))), arrow(entry, -1, "踩")),
    original, el("div", { class: "c2" }, entry.rewrite), el("div", { class: "c3" }, entry.reason));
}

function render() {
  const newest = (a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id;
  const order = sort === "new" ? newest : (a, b) => score(b) - score(a) || newest(a, b);
  // 踩得太多的收起来；自己刚写的放最上面，免得找不到。
  const shown = entries.filter((e) => score(e) > -5 || mine.has(e.id))
    .sort((a, b) => mine.has(b.id) - mine.has(a.id) || order(a, b));
  $("list").replaceChildren(...(shown.length ? shown.map(row) : [el("li", { class: "empty" }, "还没有人写，来写第一句。")]));
  $("count").textContent = `${shown.length} 句`;
}

function say(text, bad = false) {
  $("message").textContent = text;
  $("message").className = bad ? "bad" : "";
}

/* ---------- 赞和踩 ---------- */

const sending = new Set();
const mineVote = (entry) => votes[entry.id] ?? 0;

function repaint(entry) {
  const old = document.querySelector(`[data-id="${entry.id}"]`);
  if (!old) return;
  const focused = old.contains(document.activeElement) && document.activeElement.className;
  const fresh = row(entry);
  old.replaceWith(fresh);
  if (focused) fresh.querySelector(`.${focused}`)?.focus({ preventScroll: true });
}

/** 只改界面和本地记录：把自己对这一句的态度换成 value。 */
function setVote(entry, value) {
  entry.up += (value === 1) - (mineVote(entry) === 1);
  entry.down += (value === -1) - (mineVote(entry) === -1);
  if (value) votes[entry.id] = value; else delete votes[entry.id];
  repaint(entry);
}

async function vote(entry, value) {
  let saved = mineVote(entry);
  setVote(entry, saved === value ? 0 : value); // 先改界面，点下去马上有反应
  if (sending.has(entry.id)) return; // 上一次还在路上，它回来后会接着发最新的
  sending.add(entry.id);
  try {
    while (mineVote(entry) !== saved) {
      const wanted = mineVote(entry);
      const [latest] = await api("rpc/vote_entry", { p_entry: entry.id, p_visitor: visitor, p_value: wanted });
      saved = wanted;
      if (mineVote(entry) === wanted) Object.assign(entry, latest);
    }
  } catch (error) {
    setVote(entry, saved);
    say(error.message, true);
  }
  sending.delete(entry.id);
  store.set("votes", votes);
  repaint(entry);
}

/* ---------- 发布 ---------- */

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, v.trim()]));
  const missing = !text.original ? "original" : !text.rewrite && !text.reason ? "rewrite" : "";
  for (const field of form.querySelectorAll("textarea")) field.setAttribute("aria-invalid", String(field.name === missing));
  if (missing) {
    say(missing === "original" ? "先写下原句" : "写一下怎么改，或者为什么别扭", true);
    form.elements[missing].focus();
    return;
  }
  $("send").disabled = true;
  say("正在发布……");
  try {
    const [entry] = await api("rpc/submit_entry", { p_original: text.original, p_rewrite: text.rewrite, p_reason: text.reason });
    entries.push(entry);
    mine.add(entry.id);
    form.reset();
    render();
    say("发布了");
  } catch (error) {
    say(error.message, true);
  }
  $("send").disabled = false;
});

form.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) form.requestSubmit();
});

for (const button of document.querySelectorAll("[data-sort]")) {
  button.addEventListener("click", () => {
    sort = button.dataset.sort;
    document.querySelectorAll("[data-sort]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    render();
  });
}

/* ---------- 启动 ---------- */

site = await (await fetch("data/site.json", { cache: "no-cache" })).json();
$("rule").textContent = `收录规则：赞比踩多 ${site.rule.min_net} 个，放满 ${site.rule.min_hours} 小时，再由维护者看过，就会写进技能并自动发新版。`;
// 先放上次保存的列表，不让人对着空白等；拿到最新的再换。
entries = site.snapshot;
render();
try {
  const latest = await api("entries?select=id,original,rewrite,reason,up,down,builtin,created_at&order=id.desc&limit=1000");
  entries = latest.map((e) => (sending.has(e.id) && entries.find((old) => old.id === e.id)) || e);
  $("send").disabled = false;
  render();
} catch {
  say("暂时连不上服务器，下面是之前保存的内容，现在不能发布和点赞", true);
}
