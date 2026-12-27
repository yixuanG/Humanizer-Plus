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
  if (!response.ok) throw new Error(data?.code === "P0001" ? data.message : "出错了，过一会儿再试");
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

const isIn = (entry) => entry.builtin || site.accepted.includes(entry.id); // 开张时放的就是技能里已有的例子

function brushButton(entry) {
  const button = el("button", { type: "button", class: "brush", title: "刷牙" }, $("brush-icon").content.cloneNode(true), el("span", { class: "times" }));
  button.addEventListener("click", () => brush(entry));
  return button;
}

/** 只更新按钮，不重建整行，动画才不会被打断。 */
function paint(entry, button = document.querySelector(`[data-id="${entry.id}"] .brush`)) {
  if (!button) return;
  button.setAttribute("aria-pressed", String(Boolean(votes[entry.id])));
  button.setAttribute("aria-label", `刷牙，现在 ${entry.up} 次`);
  button.querySelector(".times").textContent = entry.up || "";
}

function row(entry) {
  const button = brushButton(entry);
  paint(entry, button);
  return el("li", { class: `cols${mine.has(entry.id) ? " fresh" : ""}`, "data-id": entry.id },
    el("div", { class: "original" }, entry.original), el("div", { class: "rewrite" }, entry.rewrite), el("div", { class: "reason" }, entry.reason),
    el("div", { class: "vote" }, button), ...(isIn(entry) ? [el("img", { class: "stamp", src: "stamp.svg", alt: "已收录" })] : []));
}

function render() {
  const newest = (a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id;
  const order = sort === "new" ? newest : (a, b) => b.up - a.up || newest(a, b);
  // 自己刚写的放最上面，免得找不到。
  const shown = entries.filter((e) => sort !== "in" || isIn(e)).sort((a, b) => mine.has(b.id) - mine.has(a.id) || order(a, b));
  $("list").replaceChildren(...(shown.length ? shown.map(row) : [el("li", { class: "empty" }, "还没有人写，来写第一句。")]));
}

function say(text, bad = false) {
  $("message").textContent = text;
  $("message").className = bad ? "bad" : "";
}

/* ---------- 刷牙 ---------- */

const sending = new Set();
const brushed = (entry) => (votes[entry.id] ? 1 : 0);

/** 只改界面和本地记录。 */
function setBrushed(entry, value) {
  entry.up += value - brushed(entry);
  if (value) votes[entry.id] = 1; else delete votes[entry.id];
  paint(entry);
}

function animate(entry) {
  const button = document.querySelector(`[data-id="${entry.id}"] .brush`);
  button.classList.remove("brushing");
  void button.offsetWidth; // 连点时让动画从头播
  button.classList.add("brushing");
  clearTimeout(button.timer);
  button.timer = setTimeout(() => button.classList.remove("brushing"), 900);
}

async function brush(entry) {
  let saved = brushed(entry);
  setBrushed(entry, 1 - saved); // 先改界面，点下去马上有反应
  if (brushed(entry)) animate(entry);
  if (sending.has(entry.id)) return; // 上一次还在路上，它回来后会接着发最新的
  sending.add(entry.id);
  try {
    while (brushed(entry) !== saved) {
      const wanted = brushed(entry);
      const [latest] = await api("rpc/vote_entry", { p_entry: entry.id, p_visitor: visitor, p_value: wanted });
      saved = wanted;
      if (brushed(entry) === wanted) entry.up = latest.up;
    }
  } catch (error) {
    setBrushed(entry, saved);
    say(error.message, true);
  }
  sending.delete(entry.id);
  store.set("votes", votes);
  paint(entry);
}

/* ---------- 发布 ---------- */

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("send").disabled) return; // 快捷键不经过按钮，也要拦
  const text = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, v.trim()]));
  const missing = !text.original ? "original" : !text.rewrite && !text.reason ? "rewrite" : "";
  for (const field of form.querySelectorAll("textarea")) field.setAttribute("aria-invalid", String(field.name === missing));
  if (missing) {
    say(missing === "original" ? "先写下原句" : "“更自然的表达”和“哪里别扭”至少填一个", true);
    form.elements[missing].focus();
    return;
  }
  $("send").disabled = true;
  say("正在发布…");
  try {
    const [entry] = await api("rpc/submit_entry", { p_original: text.original, p_rewrite: text.rewrite, p_reason: text.reason, p_visitor: visitor });
    entries.push(entry);
    mine.add(entry.id);
    form.reset();
    render();
    say("已发布");
    refreshStats();
  } catch (error) {
    say(error.message, true);
  }
  $("send").disabled = false;
});

form.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.isComposing) form.requestSubmit();
});

function sortBy(name) {
  sort = name;
  document.querySelectorAll("[data-sort]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sort === name)));
  render();
}
for (const button of document.querySelectorAll("[data-sort]")) button.addEventListener("click", () => sortBy(button.dataset.sort));

/* ---------- 安装：切换标签、复制 ---------- */

const tabs = [...document.querySelectorAll("[role=tab]")];
function pick(tab) {
  for (const t of tabs) {
    t.setAttribute("aria-selected", String(t === tab));
    t.tabIndex = t === tab ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = t !== tab;
  }
}
for (const tab of tabs) {
  tab.addEventListener("click", () => pick(tab));
  tab.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    const step = event.key === "ArrowRight" ? 1 : tabs.length - 1;
    const other = tabs[(tabs.indexOf(tab) + step) % tabs.length];
    pick(other);
    other.focus();
  });
}

for (const button of document.querySelectorAll(".copy")) {
  button.addEventListener("click", async () => {
    const source = button.previousElementSibling;
    try {
      await navigator.clipboard.writeText(source.textContent);
      button.textContent = "已复制";
    } catch {
      // 有些浏览器不让网页写剪贴板，就替人选中，自己按复制。
      getSelection().selectAllChildren(source);
      button.textContent = "请手动复制";
    }
    clearTimeout(button.timer);
    button.timer = setTimeout(() => { button.textContent = "复制"; }, 1600);
  });
}

/* ---------- 规则弹窗 ---------- */

const rules = $("rules");
$("rules-open").addEventListener("click", () => rules.showModal());
rules.addEventListener("click", (event) => { if (event.target === rules) rules.close(); }); // 点蒙版也关
const smooth = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
$("rules-close").addEventListener("click", () => {
  rules.close();
  form.elements.original.focus({ preventScroll: true });
  form.scrollIntoView({ block: "center", behavior: smooth() });
});
$("show-in").addEventListener("click", () => {
  rules.close();
  sortBy("in");
  document.querySelector("[data-sort=in]").focus({ preventScroll: true });
  $("list").scrollIntoView({ block: "start", behavior: smooth() });
});

/* ---------- 多少人、多少条：条数是列表里的总数 ---------- */

function showStats(stats) {
  if (!stats) return;
  $("people").textContent = stats.people;
  $("sentences").textContent = stats.sentences;
  $("tally").hidden = false;
}
const refreshStats = () => api("rpc/site_stats", {}).then(([stats]) => showStats(stats)).catch(() => {});

/* ---------- 启动 ---------- */

site = await (await fetch("data/site.json", { cache: "no-cache" })).json();
showStats(site.stats);
// 先放上次保存的列表，不让人对着空白等；拿到最新的再换。
entries = site.snapshot;
render();
try {
  const latest = await api("entries?select=id,original,rewrite,reason,up,builtin,created_at&order=id.desc&limit=1000");
  entries = latest.map((e) => (sending.has(e.id) && entries.find((old) => old.id === e.id)) || e);
  $("send").disabled = false;
  render();
  refreshStats();
} catch {
  say("暂时连不上服务器，现在还不能发布和刷牙。", true);
}
