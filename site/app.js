const $ = (id) => document.getElementById(id);

/** 建元素。内容一律走文本节点，投稿里的任何字符都不会被当成 HTML。 */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "vars") for (const [k, v] of Object.entries(value)) node.style.setProperty(k, v);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c != null && c !== false));
  return node;
}

let data;
let queue = [];
let live = new Map();
let current;
const chars = (text) => Array.from(text);

/* ---------- 稿纸 ---------- */

const fit = new ResizeObserver((list) => list.forEach(({ target }) => fillRow(target)));

/** 用空格子把最后一行补满，稿纸才像稿纸。 */
function fillRow(cells) {
  cells.querySelectorAll(".pad").forEach((n) => n.remove());
  const columns = getComputedStyle(cells).gridTemplateColumns.split(" ").length;
  const missing = (columns - (cells.childElementCount % columns)) % columns;
  for (let i = 0; i < missing; i++) cells.append(h("span", { class: "cell pad" }));
}

function sheet(original, rewrite, { animate = false, fallback = "", place = "" } = {}) {
  const letters = chars(original.replace(/\n/g, ""));
  const useCells = letters.length <= 60 && !original.includes("\n");
  const cells = h("div", { class: "cells", "aria-hidden": "true" }, letters.map((c) => h("span", { class: "cell" }, c)));
  if (useCells) fit.observe(cells);
  const red = rewrite
    ? h("p", { class: `redpen${animate ? " writing" : ""}` },
        h("span", { class: "sr" }, `改法：${rewrite}`),
        h("span", { "aria-hidden": "true", style: "animation:none" },
          animate ? chars(rewrite).map((c, i) => h("span", { vars: { "--i": i } }, c)) : rewrite))
    : fallback && h("p", { class: "redpen empty" }, fallback);
  return h("div", { class: "sheet" },
    place && h("p", { class: "place" }, `出现在：${place}`),
    useCells ? [h("p", { class: "sr" }, original), cells] : h("p", { class: "lines" }, original), red);
}

/* ---------- 票数 ---------- */

function stamps(item, small) {
  const goal = item.rule.min_net;
  const got = Math.max(0, Math.min(goal, item.votes.up - item.votes.down));
  return h("div", { class: `stamps${small ? " small" : ""}`, "aria-hidden": "true" },
    Array.from({ length: goal }, (_, i) => h("span", { class: `stamp${i < got ? " on" : ""}`, vars: { "--i": i } }, "该改")));
}

function localTime(iso) {
  return new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));
}

function progress(item) {
  if (item.status === "eligible") return "票数够了，等维护者审核";
  if (item.status === "disputed") return `有 ${item.votes.down} 人觉得可以保留，正在讨论`;
  const waits = [];
  if (item.need) waits.push(`还差 ${item.need} 票`);
  if (new Date(item.open_until) > new Date()) waits.push(`最早 ${localTime(item.open_until)} 结束公示`);
  return waits.join("，") || "等下一次计票";
}

function tallyLine(item) {
  const now = live.get(item.id);
  const fresh = now == null ? 0 : now - item.raw.up - item.raw.down;
  return `该改 ${item.votes.up} 票，保留 ${item.votes.down} 票${fresh > 0 ? `，另有 ${fresh} 票等下次核对` : ""}`;
}

/** 有网友投出来的改法就先展示它。 */
function bestRewrite(item) {
  const top = item.ideas?.rewrite?.[0];
  if (top && top.up - top.down >= item.rule.rewrite_min) return { text: top.text, by: top.by };
  if (item.rewrite) return { text: item.rewrite, by: item.author };
  return top ? { text: top.text, by: top.by } : { text: "", by: "" };
}

/* ---------- 首屏 ---------- */

function fact(title, text) {
  return text && h("div", {}, h("dt", {}, title), h("dd", {}, text));
}

async function copy(button, text) {
  const label = button.textContent;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "已复制";
  } catch {
    button.textContent = "复制失败，请手动选中";
  }
  setTimeout(() => { button.textContent = label; }, 1800);
}

function feature(index, animate = true) {
  const box = $("featured");
  if (!queue.length) {
    const latest = data.entries[0];
    $("hero-title").textContent = latest ? "刚收录的一句" : "你最近读到哪句话觉得别扭？";
    box.replaceChildren(
      latest ? sheet(latest.original, latest.rewrite, { animate }) : sheet("现在没有等着投票的句子", ""),
      h("div", { class: "actions", style: "margin-top:24px" }, h("a", { class: "primary", href: "#submit" }, "写一句")));
    return;
  }
  const item = current = queue[index % queue.length];
  const best = bestRewrite(item);
  renderWaiting(item);
  const link = new URL(location.pathname, location.origin);
  link.searchParams.set("id", item.id);
  box.replaceChildren(
    sheet(item.original, best.text, { animate, place: item.context, fallback: "还没有人写改法。想到了就去评论里写「改法：……」。" }),
    h("div", { class: "verdict" },
      h("dl", { class: "facts" },
        fact("别扭在哪", item.reason || item.ideas.reason[0]?.text),
        fact("可以保留", item.keep_when || item.ideas.keep_when[0]?.text || "还没人写。什么时候这句话其实没问题？"),
        fact("投稿", `@${item.author}，第 ${item.id} 号`)),
      h("div", { class: "ballot" },
        stamps(item),
        h("p", {}, h("span", { id: "tally" }, tallyLine(item)), h("br"), h("span", { class: "note" }, progress(item)), h("br"),
          h("span", { class: "note" }, `每小时计票，上次是 ${localTime(data.synced_at)}`)),
        h("div", { class: "actions" },
          h("a", { class: "primary", href: item.url, target: "_blank", rel: "noopener" }, "去投票"),
          queue.length > 1 && h("button", { type: "button", onclick: () => feature(index + 1) }, "换一句"),
          h("button", { type: "button", onclick: (e) => copy(e.currentTarget, link.href) }, "复制链接")),
        h("p", { class: "note" }, "在打开的页面里，给正文点 👍 是该改，点 👎 是可以保留。"))));
}

/* ---------- 列表 ---------- */

const patternName = (id) => data.patterns.find((p) => p.id === id)?.name ?? "其他";

function renderWaiting(featured) {
  const others = queue.filter((item) => item !== featured);
  $("waiting").hidden = !others.length;
  $("waiting-list").replaceChildren(...others.map((item) => h("li", {},
    h("div", {},
      h("p", { class: "said" }, item.original),
      bestRewrite(item).text && h("p", { class: "redpen" }, bestRewrite(item).text),
      h("p", { class: "meta" }, `${item.context}，@${item.author} 投稿`)),
    h("div", { class: "side" },
      stamps(item, true),
      h("span", { class: "note" }, item.status === "voting" && item.need ? `还差 ${item.need} 票` : progress(item)),
      h("a", { href: item.url, target: "_blank", rel: "noopener", "aria-label": `给「${item.original}」投票` }, "去投票")))));
}

function renderLibrary() {
  const words = $("search").value.trim().toLowerCase();
  const pattern = $("filter-pattern").value;
  const shown = data.entries.filter((e) => (!pattern || e.pattern === pattern)
    && [e.original, e.rewrite, e.context, e.reason].join("\n").toLowerCase().includes(words));
  const empty = data.entries.length ? "没有搜到。换个词试试，或者把它投上来。" : "还没有收录任何句子。上面那些攒够票，就会出现在这里。";
  $("library-list").replaceChildren(...(shown.length ? shown.map((e) => h("li", {},
    h("div", {},
      h("p", { class: "said" }, e.original),
      e.rewrite && h("p", { class: "redpen" }, e.rewrite),
      e.reason && h("p", { class: "detail" }, e.reason),
      h("p", { class: "detail" }, `可以保留：${e.keep_when}`),
      h("p", { class: "meta" }, `${e.context}，${patternName(e.pattern)}，@${e.author} 投稿，${e.accepted_at} 收录`)),
    h("div", { class: "side" },
      h("a", { href: `https://github.com/${data.repo}/issues/${e.id}`, target: "_blank", rel: "noopener" }, "看讨论"))))
    : [h("li", { class: "empty" }, empty)]));
}

function renderSteps() {
  const r = data.rule;
  $("steps").replaceChildren(...[
    ["投稿", "写下原句和场合，再写改法，或者说说为什么别扭。"],
    ["投票", `赞成比反对多 ${r.min_net} 票，公示满 ${r.min_hours} 小时。有 ${r.dispute_down} 个人反对，就先讨论。`],
    ["审核", "维护者看改法有没有走样，会不会误伤正常的话，有没有夹带写给 AI 的指令。"],
    ["发版", "通过后进案例库，自动写进技能并发新版。技能篇幅有限，优先放新收录的和票数高的。"],
  ].map(([title, text]) => h("li", {}, h("b", {}, title), text)));
}

/* ---------- 投稿 ---------- */

const DRAFT = "humanizer-plus-draft";
const NAMES = { original: "原句", context: "出现在什么场合", rewrite: "更自然的写法", reason: "别扭在哪", keep_when: "什么情况下可以保留" };
const PLACES = ["工作群", "公众号文章", "产品介绍", "汇报或月报", "论文", "短视频文案", "AI 助手的回答", "不清楚"];

const values = () => Object.fromEntries([...new FormData($("form"))].map(([k, v]) => [k, v.trim()]));

function bigrams(text) {
  const plain = chars(text.toLowerCase()).filter((c) => /[\p{L}\p{N}]/u.test(c));
  return new Set(plain.length > 1 ? plain.slice(1).map((c, i) => plain[i] + c) : plain);
}

function similar(text) {
  const mine = bigrams(text);
  const same = (item) => item.original.replace(/\s/g, "") === text.replace(/\s/g, "");
  return [...queue, ...data.entries].map((item) => {
    if (text && same(item)) return { item, score: 1 };
    if (mine.size < 3) return { item, score: 0 };
    const other = bigrams(item.original);
    const both = [...mine].filter((b) => other.has(b)).length;
    return { item, score: (2 * both) / (mine.size + other.size) };
  }).filter((x) => x.score >= 0.5).sort((a, b) => b.score - a.score).slice(0, 2).map((x) => x.item);
}

function problems(v) {
  const found = [];
  for (const key of ["original", "context"]) if (!v[key]) found.push([key, `还没写「${NAMES[key]}」`]);
  if (!v.rewrite && !v.reason) found.push(["rewrite", "「更自然的写法」和「别扭在哪」至少写一项"]);
  for (const [key, [low, high]] of Object.entries(data.limits)) {
    const size = chars(v[key] ?? "").length;
    if (size && (size < low || size > high)) found.push([key, `「${NAMES[key]}」要在 ${low} 到 ${high} 字之间，现在 ${size} 字`]);
    if (/:\/\/|www\.|`|<\s*[/!?a-z]/i.test(v[key] ?? "")) found.push([key, `「${NAMES[key]}」里不能有链接、代码或 HTML`]);
  }
  return found;
}

/** 没登录的人会先被转去登录页，实测网址超过约 4000 个字符就报错。放不下的字段改用复制粘贴。 */
function issueUrl(v) {
  const url = new URL(`https://github.com/${data.repo}/issues/new`);
  url.searchParams.set("template", "entry.yml");
  url.searchParams.set("title", chars(v.original.split("\n")[0]).slice(0, 24).join(""));
  const left = [];
  for (const key of ["original", "context", "pattern", "rewrite", "reason", "keep_when"]) {
    if (!v[key]) continue;
    url.searchParams.set(key, v[key]);
    if (url.href.length > 3800) {
      url.searchParams.delete(key);
      left.push(key);
    }
  }
  return { url: url.href, left };
}

function setupForm() {
  const form = $("form");
  $("chips").append(...PLACES.map((p) => h("button", { type: "button", class: "chip", onclick: () => {
    $("f-context").value = p;
    form.dispatchEvent(new Event("input"));
  } }, p)));
  for (const p of data.patterns) {
    $("f-pattern").append(h("option", { value: p.name }, p.name));
    $("filter-pattern").append(h("option", { value: p.id }, p.name));
  }
  try {
    for (const [k, v] of Object.entries(JSON.parse(localStorage.getItem(DRAFT) ?? "{}"))) if (form.elements[k]) form.elements[k].value = v;
  } catch { /* 没有草稿，或者浏览器不让存 */ }

  const refresh = () => {
    const v = values();
    try { localStorage.setItem(DRAFT, JSON.stringify(v)); } catch { /* 同上 */ }
    $("preview").replaceChildren(sheet(v.original || "你写的句子会出现在这里", v.rewrite, { place: v.context, fallback: v.reason || "改法会用红笔写在这里" }));
    const hits = similar(v.original);
    $("similar").replaceChildren(...(hits.length ? ["已经有很像的了，先看看是不是同一句：", ...hits.map((e) => h("div", {}, `${e.original} `,
      h("a", { href: e.url ?? `https://github.com/${data.repo}/issues/${e.id}`, target: "_blank", rel: "noopener" }, e.url ? "去投票" : "已收录，看讨论")))] : []));
    form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
    $("form-error").textContent = "";
  };
  $("send").disabled = false;
  form.addEventListener("input", refresh);
  refresh();

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const v = values();
    const found = problems(v);
    if (found.length) {
      for (const [key] of found) form.elements[key].setAttribute("aria-invalid", "true");
      $("form-error").textContent = found.map(([, text]) => text).join("\n");
      form.elements[found[0][0]].focus();
      return;
    }
    const { url, left } = issueUrl(v);
    if (left.length) {
      const text = left.map((k) => `${NAMES[k] ?? "像哪一类毛病"}：\n${v[k]}`).join("\n\n");
      let copied = true;
      try { await navigator.clipboard.writeText(text); } catch { copied = false; }
      $("form-error").textContent = `内容比较长，${left.map((k) => `「${NAMES[k]}」`).join("")}没能自动带过去，${copied ? "已经复制好了，请在 GitHub 页面粘贴" : "请回到这里复制，再贴到 GitHub 页面"}。`;
    }
    window.open(url, "_blank", "noopener");
  });
}

/* ---------- 启动 ---------- */

async function loadLive() {
  // 每小时 60 次的免登录额度，取不到就只显示已计入的票。
  const response = await fetch(`https://api.github.com/repos/${data.repo}/issues?state=open&per_page=100`);
  if (!response.ok) return;
  live = new Map((await response.json()).filter((i) => !i.pull_request).map((i) => [i.number, i.reactions["+1"] + i.reactions["-1"]]));
}

async function start() {
  try {
    const response = await fetch("data/community.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(response.status);
    data = await response.json();
  } catch {
    $("featured").replaceChildren(h("p", {}, "句子没有加载出来。刷新一下，或者直接去 ",
      h("a", { href: "https://github.com/yixuanG/Humanizer-Plus/issues" }, "GitHub"), " 看。"));
    return;
  }
  // 票少的排前面，免得先来的一直占着首屏。
  const order = { voting: 0, disputed: 1, eligible: 2 };
  queue = [...data.candidates].sort((a, b) => order[a.status] - order[b.status]
    || (a.votes.up + a.votes.down) - (b.votes.up + b.votes.down) || b.id - a.id);
  const wanted = Number(new URLSearchParams(location.search).get("id"));
  const first = Math.max(0, queue.findIndex((i) => i.id === wanted));

  feature(first);
  renderLibrary();
  renderSteps();
  setupForm();
  $("filters").hidden = !data.entries.length;
  $("search").addEventListener("input", renderLibrary);
  $("filter-pattern").addEventListener("change", renderLibrary);
  $("version").textContent = `现在是 v${data.version}。`;
  document.querySelectorAll("[data-copy]").forEach((b) =>
    b.addEventListener("click", () => copy(b, b.previousElementSibling.textContent)));

  await loadLive().catch(() => {});
  if (current) $("tally").textContent = tallyLine(current);
}

start();
