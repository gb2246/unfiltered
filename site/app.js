// unfiltered: type a product, get a verdict from real comments.
// Static site: the nightly pipeline writes /data/*.json, and the live engine answers new products.
const main = document.getElementById("main");
const D = {};
const SENT = { Positive: "pos", Mixed: "mix", Neutral: "neu", Negative: "neg" };
const SENT_LABEL = { pos: "Loved it", mix: "Mixed feelings", neu: "Neutral or a question", neg: "Not a fan" };
const PRODUCT_TOPICS = ["shade", "price", "texture", "longevity", "skin", "packaging"];
const PHRASE = { shade: "the shades", price: "the price", texture: "the texture and finish", longevity: "how long it lasts",
                 skin: "what it does for skin", packaging: "the packaging" };
const TILE = {  // eyeshadow pans: one per comment
  pos: ["#E36888", "#EE8FAA", "#D9577D", "#F4A3BA"],
  mix: ["#F2D88F", "#EBCB73", "#F6E1A6"],
  neu: ["#E8D6CF", "#D9C3BB", "#F1E4DF"],
  neg: ["#F08C21", "#F4A04A", "#E07A12"],
};
const COL = { pos: "#E36888", mix: "#F2D88F", neu: "#E8D6CF", neg: "#F08C21" };

// Comment text comes from the public: always escaped before it reaches the page.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const enc = (s) => encodeURIComponent(s);
const pct = (x) => (x == null || Number.isNaN(x) ? "–" : `${Math.round(x)}%`);
const fmt = (n) => Number(n).toLocaleString("en-IN");
const rnd = (i) => { const x = Math.sin(i * 12.9898) * 43758.5453; return x - Math.floor(x); };  // stable "random"
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const store = {
  get() { try { return JSON.parse(localStorage.getItem("unf-compare") || "[]"); } catch { return []; } },
  set(v) { store.mem = v; try { localStorage.setItem("unf-compare", JSON.stringify(v)); } catch { /* private mode: this visit only */ } },
  mem: null,
};
const compareList = () => store.mem ?? (store.mem = store.get());

async function getJSON(name, optional = false) {
  const r = await fetch(`data/${name}.json`);
  if (!r.ok) { if (optional) return null; throw new Error(`${name}: ${r.status}`); }
  return r.json();
}
async function load() {
  const names = ["summary", "brands", "products", "findings", "rhode_timeline"];
  const res = await Promise.all(names.map((n) => getJSON(n)));
  names.forEach((n, i) => (D[n] = res[i]));
  [D.topics, D.card, D.graph] = await Promise.all([getJSON("topics", true), getJSON("model_card", true), getJSON("graph", true)]);
  D.all = [...D.products, ...D.brands];
  const hypes = D.all.filter((c) => !c.low_data).map((c) => c.hype).sort((a, b) => a - b);
  D.median = hypes[Math.floor(hypes.length / 2)];
  D.live = {};
  document.getElementById("updated").textContent =
    `Updated ${D.summary.updated}. ${fmt(D.summary.comments)} comments posted between ${D.summary.date_from.slice(0, 7)} and ${D.summary.date_to.slice(0, 7)}.`;
  updateCount();
}
const updateCount = () => { const n = compareList().length; document.getElementById("cmp-count").textContent = n || ""; };
const find = (name) => D.all.find((c) => c.name.toLowerCase() === name.toLowerCase()) || D.live[name.toLowerCase()];
function setNav(name) {
  document.body.classList.toggle("is-home", name === "home-hero");
  document.querySelectorAll("[data-nav]").forEach((a) => (a.dataset.nav === name || (name === "home-hero" && a.dataset.nav === "home"))
    ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
}

// ------------------------------------------------------------------ states
const errorPage = (title, msg, retry = true) => `<div class="state" role="alert">
  <svg class="cracked" viewBox="0 0 100 100" aria-hidden="true">
    <rect x="8" y="8" width="84" height="84" rx="10" fill="#F4CBD7"/><rect x="8" y="8" width="84" height="84" rx="10" fill="url(#jg-unknown)" filter="url(#jelly)"/>
    <path d="M50 8 L44 34 L58 46 L40 64 L52 92" fill="none" stroke="#fff" stroke-width="3.5" stroke-linejoin="round"/>
    <path d="M58 46 L84 40" fill="none" stroke="#fff" stroke-width="2.5"/></svg>
  <h1>${esc(title)}</h1><p class="measure">${esc(msg)}</p>
  <div class="actions">${retry ? `<button class="btn gel" type="button" onclick="location.reload()">Try again</button>` : ""}<a class="btn line" href="#/">Back to search</a></div></div>`;

// ------------------------------------------------------------------ jelly words
// The verdict is written in the same glossy gel as the logo (SVG filter in index.html).
function jelly(text, tone, cls = "verdict-word") {
  return `<svg class="jelly ${cls}" data-jelly viewBox="0 -1000 ${text.length * 610 + 200} 1400" role="img" aria-label="${esc(text)}">
    <text x="100" y="0" font-size="1000" fill="url(#jg-${tone})" filter="url(#jelly)">${esc(text)}</text></svg>`;
}
function fitJelly() {
  document.querySelectorAll("svg[data-jelly]").forEach((s) => {
    try { const b = s.querySelector("text").getBBox(); if (b.width) s.setAttribute("viewBox", `${b.x - 90} ${b.y - 90} ${b.width + 180} ${b.height + 230}`); } catch { /* keep estimate */ }
  });
}
if (document.fonts) document.fonts.ready.then(fitJelly);

// ------------------------------------------------------------------ verdict + summary
// Judged against every other product, so it stays fair whichever sentiment model is in use.
function verdict(c) {
  const [lo, hi] = c.hype_ci || [null, null];
  if (c.low_data || lo == null || hi - lo > 30)
    return { key: "unknown", word: "not enough data", label: "Not enough data", why: `Only ${fmt(c.comments)} comments, not enough to judge it fairly yet.` };
  const M = D.median;
  if (lo > M) return { key: "buy", word: "worth the hype", label: "Worth the hype", why: `More loved than most products.` };
  if (hi < M) return { key: "skip", word: "think twice", label: "Think twice", why: `Less loved than most products.` };
  return { key: "mixed", word: "mixed bag", label: "Mixed bag", why: `About as loved as a typical product. Whether it's for you depends on what you care about.` };
}
function prosCons(c) {
  const topics = c.aspects.filter((a) => PRODUCT_TOPICS.includes(a.key) && a.mentions >= 8);
  const cons = topics.map((a) => ({ ...a, w: a.mention_pct * a.negative_pct })).filter((a) => a.negative_pct >= 12).sort((a, b) => b.w - a.w).slice(0, 3);
  const conKeys = new Set(cons.map((a) => a.key));
  const pros = topics.map((a) => ({ ...a, w: a.mention_pct * a.positive_pct }))
    .filter((a) => a.positive_pct >= 40 && (!conKeys.has(a.key) || a.positive_pct > 3 * a.negative_pct)).sort((a, b) => b.w - a.w).slice(0, 3);
  return { pros, cons };
}
function summaryLine(c) {
  const { pros, cons } = prosCons(c);
  const join = (xs) => xs.length === 1 ? xs[0] : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
  const parts = [];
  if (pros.length) parts.push(`People love ${join(pros.slice(0, 2).map((a) => PHRASE[a.key]))}.`);
  if (cons.length) parts.push(`The main complaint is ${PHRASE[cons[0].key]}.`);
  else if (pros.length) parts.push("No single complaint stands out.");
  return parts.join(" ") || "Comments are mostly questions and small talk, with few clear opinions on the product.";
}

// ------------------------------------------------------------------ mosaic ribbon
function tileStyle(s, i) { const pal = TILE[s] || TILE.neu; return `--c:${pal[Math.floor(rnd(i) * pal.length)]};--ang:${Math.round(rnd(i + 3) * 360)}deg`; }
function wireRibbon(wall, tiles, peek) {
  const show = (btn) => {
    const t = tiles[+btn.dataset.i];
    wall.querySelectorAll('[aria-pressed="true"]').forEach((b) => b.setAttribute("aria-pressed", "false"));
    btn.setAttribute("aria-pressed", "true");
    const host = (wall.closest('.band-host, .band, .ribbon-wrap') || wall.parentElement).getBoundingClientRect(), r = btn.getBoundingClientRect();
    peek.className = `peek ${t.s}`;
    peek.innerHTML = `<b>${SENT_LABEL[t.s]}</b>${esc(t.t)}`;
    peek.hidden = false;
    const w = peek.offsetWidth;
    const x = Math.max(8, Math.min(r.left - host.left + r.width / 2 - w / 2, host.width - w - 8));
    const y = r.top - host.top - peek.offsetHeight - 10;
    peek.style.left = `${x}px`;
    peek.style.top = `${y < -40 ? r.bottom - host.top + 10 : y}px`;
  };
  const hide = () => { peek.hidden = true; };
  ["mouseover", "focusin", "click"].forEach((ev) => wall.addEventListener(ev, (e) => e.target.classList.contains("gt") && show(e.target)));
  wall.addEventListener("mouseleave", hide);
  wall.addEventListener("focusout", (e) => { if (!wall.contains(e.relatedTarget)) hide(); });
}


// ------------------------------------------------------------------ painted product illustrations
// Simple product shapes, roughened with an SVG "gouache" filter so they look hand-painted.
function kindOf(name) {
  const n = name.toLowerCase();
  if (/mascara/.test(n)) return "mascara";
  if (/blush|easy bake|powder/.test(n)) return "blush";
  if (/lipstick|pillow talk|contour/.test(n)) return "lipstick";
  if (/lip|gloss|balm|glow oil|tint/.test(n)) return "gloss";
  if (/skin|milk|serum|minimalist|foundation|9to5/.test(n)) return "bottle";
  return "palette";
}
const INK = "#4A1D31";
function painted(kind, c1 = "#E36888", c2 = "#F6B8CB") {
  const shapes = {
    gloss: `<rect x="38" y="6" width="24" height="30" rx="5" fill="${INK}" opacity=".85"/><rect x="34" y="34" width="32" height="76" rx="12" fill="${c2}"/>
      <rect x="39" y="40" width="22" height="64" rx="9" fill="${c1}"/><rect x="43" y="44" width="5" height="52" rx="2.5" fill="#fff" opacity=".55"/>`,
    lipstick: `<rect x="32" y="70" width="36" height="42" rx="4" fill="${INK}" opacity=".85"/><rect x="34" y="58" width="32" height="14" rx="2" fill="#E8C36A"/>
      <path d="M38 58 V30 Q38 18 50 10 Q62 16 62 26 V58 Z" fill="${c1}"/><path d="M42 54 V30 Q42 22 48 17" stroke="#fff" stroke-width="3" fill="none" opacity=".5" stroke-linecap="round"/>`,
    blush: `<ellipse cx="50" cy="40" rx="36" ry="22" fill="#D8D2DC"/><ellipse cx="50" cy="40" rx="29" ry="16" fill="#EDE9F0"/>
      <ellipse cx="50" cy="84" rx="40" ry="26" fill="${INK}" opacity=".85"/><ellipse cx="50" cy="82" rx="31" ry="18" fill="${c1}"/>
      <ellipse cx="42" cy="77" rx="12" ry="5" fill="#fff" opacity=".45"/>`,
    bottle: `<rect x="42" y="6" width="16" height="22" rx="7" fill="${INK}" opacity=".85"/><rect x="40" y="26" width="20" height="12" rx="2" fill="#E8C36A"/>
      <rect x="26" y="38" width="48" height="74" rx="10" fill="${c2}"/><rect x="31" y="58" width="38" height="30" rx="3" fill="#FFFBF0"/>
      <rect x="35" y="66" width="30" height="4" rx="2" fill="${c1}"/><rect x="35" y="74" width="20" height="4" rx="2" fill="${c1}" opacity=".6"/><rect x="30" y="42" width="6" height="58" rx="3" fill="#fff" opacity=".45"/>`,
    mascara: `<rect x="44" y="4" width="12" height="44" rx="5" fill="${INK}" opacity=".85"/><rect x="40" y="46" width="20" height="66" rx="9" fill="${c1}"/>
      <rect x="44" y="52" width="4" height="52" rx="2" fill="#fff" opacity=".5"/>`,
    palette: `<rect x="12" y="28" width="76" height="64" rx="8" fill="${INK}" opacity=".85"/>
      ${[0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => `<circle cx="${28 + c * 22}" cy="${44 + r * 18}" r="8" fill="${["#E36888", "#F08C21", "#F6B8CB", "#6698CC", "#B4B534", "#F2D88F", "#C24575", "#F7B169", "#CFC0E8"][r * 3 + c]}"/>`)).join("")}`,
  };
  return `<svg class="painted" viewBox="0 0 100 118" aria-hidden="true"><g filter="url(#gouache)">${shapes[kind] || shapes.palette}</g></svg>`;
}
const MATS = ["mat-blush", "mat-sea", "mat-matcha", "mat-tang", "mat-lilac", "mat-hot", "mat-pink", "mat-butter"];
const SHAPES = ["", "tall", "oval", "", "tall", "", "oval", "tall"];

// ------------------------------------------------------------------ home: my vanity table
function greeting() { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; }
// where each product lies on the vanity, around the mirror (left side, then right side)
const SPOTS = [[1, 4, -18], [4, 33, 12], [0, 60, -8], [15, 80, 20], [86, 3, 16], [83, 32, -14], [88, 58, 8], [72, 80, -20]];
const ITEM_COL = [["#E36888", "#FBF0D2"], ["#F08C21", "#FFFDF9"], ["#C2457A", "#FADCE5"], ["#6698CC", "#FFFDF9"], ["#B4B534", "#FFFDF9"], ["#E36888", "#DFE9F6"], ["#F08C21", "#FADCE5"], ["#B9426A", "#FBF0D2"]];
function home() {
  setNav("home");
  const popular = D.products.filter((p) => !p.low_data && !/dupe|viral|vs /i.test(p.name)).slice(0, 8);
  const pool = D.products.flatMap((p) => p.tiles || []).filter((t) => t.t.length < 120);
  const cols = window.innerWidth < 760 ? 6 : 8, rows = 4;
  const tiles = Array.from({ length: cols * rows }, (_, i) => pool[Math.floor(rnd(i + 11) * pool.length)]);
  const G = D.graph, T = D.topics, MC = D.card;
  const sp = Object.fromEntries(D.findings.sponsorship.map((g) => [g.group.startsWith("Organic") ? "org" : "spon", g]));

  // tiny previews for the lab notes, drawn from the real data
  const miniNet = G ? (() => { const byId = Object.fromEntries(G.nodes.map((n) => [n.id, n])); return `<svg viewBox="0 0 200 70" aria-hidden="true">${G.edges.slice(0, 60).map((e) => `<line x1="${10 + byId[e.source].x * 180}" y1="${6 + byId[e.source].y * 58}" x2="${10 + byId[e.target].x * 180}" y2="${6 + byId[e.target].y * 58}" stroke="#B9C9DF" stroke-width="1"/>`).join("")}${G.nodes.map((n) => `<circle cx="${10 + n.x * 180}" cy="${6 + n.y * 58}" r="${2.5 + 40 * n.pagerank}" fill="${COMM_COL[n.community % COMM_COL.length]}"/>`).join("")}</svg>`; })() : "";
  const miniBars = T ? `<svg viewBox="0 0 200 70" aria-hidden="true">${T.topics.slice(0, 12).map((t, i) => `<rect x="${i * 16.5}" y="${70 - t.share * 4.5}" width="12" height="${t.share * 4.5}" rx="3" fill="${i % 3 ? "#B9C9DF" : "#6698CC"}"/>`).join("")}</svg>` : "";
  const miniLine = (() => { const m = D.rhode_timeline.months; if (m.length < 3) return ""; return `<svg viewBox="0 0 200 70" aria-hidden="true"><polyline fill="none" stroke="#6698CC" stroke-width="2.5" points="${m.map((p, i) => `${(i / (m.length - 1)) * 196 + 2},${68 - (p.hype - 50) * 1.3}`).join(" ")}"/></svg>`; })();

  main.innerHTML = `<div class="wrap">
  <div class="vanity">
    <div class="mirror">
      <p class="hello">${greeting()}, gorgeous</p>
      <h1>Is it worth <em>the hype?</em></h1>
      <p class="sub">Type any beauty product. I read thousands of real YouTube comments so you don't have to.</p>
      <form class="finder" id="finder" role="search">
        <label for="q">Product or brand</label>
        <div class="pill"><input id="q" type="search" autocomplete="off" placeholder="Rhode lip tint, Laneige, Sugar…" aria-controls="sugg" aria-autocomplete="list">
          <button class="btn gel" type="submit">Swatch it</button></div>
        <ul id="sugg" class="suggest" role="listbox" hidden></ul>
      </form>
      <p class="try">or pick something up off my vanity</p>
    </div>
    ${[[30, 4, 0], [68, 8, .8], [27, 70, 1.6], [70, 74, .4], [50, 1, 1.2]].map(([l, t, d]) => `<svg class="star" style="left:${l}%;top:${t}%;animation-delay:${d}s" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l2.6 6.6L21.5 9l-5.3 4.5L18 21l-6-3.8L6 21l1.8-7.5L2.5 9l6.9-.4z" fill="currentColor"/></svg>`).join("")}
    <div class="items">${popular.map((p, i) => { const v = verdict(p), [x, y, r] = SPOTS[i % SPOTS.length], [c1, c2] = ITEM_COL[i % ITEM_COL.length]; return `
      <a class="item" href="#/p/${enc(p.name)}" style="left:${x}%;top:${y}%;--r:${r}deg">${painted(kindOf(p.name), c1, c2)}
        <span class="tag">${esc(p.name)}<i><span class="dot ${v.key}" style="width:.55rem;height:.55rem;margin-right:.25rem"></span>${v.label}</i></span></a>`; }).join("")}
    </div>
  </div>

  <section class="block palette-wrap band-host">
    <div>
      <h2>My comment <em>palette</em></h2>
      <p class="measure">Every pan is one real comment from the ${fmt(D.summary.comments)} I read. Tap one to read what someone actually said.</p>
      <div class="key"><span><i style="background:${TILE.pos[0]}"></i>loved it</span><span><i style="background:${TILE.mix[0]}"></i>mixed</span><span><i style="background:${TILE.neu[0]}"></i>neutral or a question</span><span><i style="background:${TILE.neg[0]}"></i>not a fan</span></div>
    </div>
    <div class="compact"><div class="ribbon" id="wall" style="--cols:${cols}" role="group" aria-label="Real comments, one eyeshadow pan each, coloured by how the person felt.">
      ${tiles.map((t, i) => `<button class="gt" style="${tileStyle(t.s, i)}" data-i="${i}" aria-label="${esc(SENT_LABEL[t.s])}" tabindex="${i % 6 === 0 ? 0 : -1}"></button>`).join("")}
    </div></div>
    <div class="peek" id="peek" hidden></div>
  </section>

  <section class="block lab-invite">
    <div><h2>Curious how it <em>knows?</em></h2><p class="muted">The brand map, the topics it found on its own, sponsored vs organic, and how accurate the model is. All in the lab.</p></div>
    <a class="btn gel" href="#/lab">Open the lab</a>
  </section>
  </div>`;
  wireRibbon(document.getElementById("wall"), tiles, document.getElementById("peek"));
  wireFinder();
}

function wireFinder() {
  const form = document.getElementById("finder"), q = document.getElementById("q"), list = document.getElementById("sugg");
  const matches = (t) => D.all.filter((c) => c.name.toLowerCase().includes(t))
    .sort((a, b) => (a.kind === "product" ? -1 : 1) - (b.kind === "product" ? -1 : 1) || b.comments - a.comments).slice(0, 7);
  q.addEventListener("input", () => {
    const t = q.value.trim().toLowerCase();
    if (t.length < 2) { list.hidden = true; return; }
    list.innerHTML = matches(t).map((c) => `<li><a role="option" href="#/p/${enc(c.name)}">${esc(c.name)}<span class="meta">${c.kind === "brand" ? "whole brand" : "product"}, ${fmt(c.comments)} comments</span></a></li>`).join("")
      + `<li><a role="option" href="#/p/${enc(q.value.trim())}">Swatch “${esc(q.value.trim())}” live<span class="meta">about 15 seconds</span></a></li>`;
    list.hidden = false;
  });
  q.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { const a = list.querySelector("a"); if (a) { e.preventDefault(); a.focus(); } } });
  list.addEventListener("keydown", (e) => {
    const links = [...list.querySelectorAll("a")], i = links.indexOf(document.activeElement);
    if (e.key === "ArrowDown" && i < links.length - 1) { e.preventDefault(); links[i + 1].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); (i > 0 ? links[i - 1] : q).focus(); }
    if (e.key === "Escape") { list.hidden = true; q.focus(); }
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const t = q.value.trim(); if (t.length < 3) return;
    const hit = find(t) || matches(t.toLowerCase())[0];
    location.hash = `#/p/${enc(hit ? hit.name : t)}`;
  });
}

// ------------------------------------------------------------------ the bloom: one petal per topic
function petalColor(a) {
  if (a.negative_pct >= 20) return ["#F08C21", "#F9C089"];
  if (a.positive_pct >= 55) return ["#E36888", "#F7A8BE"];
  if (a.positive_pct >= 40) return ["#EE8FAA", "#FADCE5"];
  return ["#E9CB79", "#FCF2D6"];
}
function bloom(c) {
  const asp = c.aspects.slice(0, 9);
  if (!asp.length) return "";
  const max = Math.max(...asp.map((a) => a.mention_pct)), n = asp.length, r0 = 46;
  const petal = (len, w) => `M0,${-r0 + 6} C${w},${-r0 - len * 0.25} ${w * 0.9},${-r0 - len * 0.85} 0,${-r0 - len} C${-w * 0.9},${-r0 - len * 0.85} ${-w},${-r0 - len * 0.25} 0,${-r0 + 6}Z`;
  const defs = asp.map((a, i) => { const [c1, c2] = petalColor(a); return `<linearGradient id="pg${i}" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="${c1}"/><stop offset="1" stop-color="${c2}"/></linearGradient>`; }).join("");
  const w = n > 6 ? 30 : 38;
  const petals = asp.map((a, i) => {
    const len = 60 + 120 * (a.mention_pct / max);
    return `<g class="petal" tabindex="0" role="button" data-i="${i}" transform="rotate(${(360 / n) * i})"
      aria-label="${esc(a.name)}: ${pct(a.mention_pct)} of comments, ${pct(a.positive_pct)} praise, ${pct(a.negative_pct)} complaints">
      <path d="${petal(len, w)}" fill="url(#pg${i})" stroke="rgba(255,255,255,.8)" stroke-width="1.2"/></g>`;
  }).join("");
  const labels = asp.map((a, i) => {
    const ang = ((360 / n) * i - 90) * Math.PI / 180, len = 60 + 120 * (a.mention_pct / max) + r0 + 16;
    const x = Math.cos(ang) * len, y = Math.sin(ang) * len, anchor = Math.abs(x) < 12 ? "middle" : x > 0 ? "start" : "end";
    return `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${anchor}" font-size="13" font-weight="600" fill="#4A1D31">${esc(a.name.split(" / ")[0].toLowerCase())}</text>`;
  }).join("");
  return `<div class="bloom-wrap">
    <svg class="bloom" viewBox="-300 -290 600 580" role="group" aria-label="Topic bloom: one petal per topic">
      <defs>${defs}<radialGradient id="ctr"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#FCF2D6"/></radialGradient></defs>
      ${petals}
      <circle r="${r0}" fill="url(#ctr)" stroke="#F2D88F" stroke-width="3"/>
      <text y="8" text-anchor="middle" font-size="30" font-family="DM Serif Display, serif" fill="#4A1D31">${pct(c.hype)}</text>
      <text y="25" text-anchor="middle" font-size="10.5" fill="#7D5563">positive</text>
      ${labels}
    </svg>
    <p class="bloom-read" id="bloom-read">Each petal is a topic. Longer petals get talked about more. Tap one for the numbers.</p>
    <div class="bloom-key"><span><i style="background:#E36888"></i>mostly praise</span><span><i style="background:#EE8FAA"></i>some praise</span><span><i style="background:#E9CB79"></i>mostly neutral</span><span><i style="background:#F08C21"></i>lots of complaints</span></div>
  </div>`;
}
function wireBloom(c) {
  const read = document.getElementById("bloom-read");
  document.querySelectorAll(".bloom .petal").forEach((p) => {
    const go = () => {
      const a = c.aspects[+p.dataset.i];
      document.querySelectorAll(".bloom .petal.on").forEach((x) => x.classList.remove("on"));
      p.classList.add("on");
      read.innerHTML = `<b>${esc(a.name)}</b>: ${pct(a.mention_pct)} of comments mention it. ${pct(a.positive_pct)} of those are praise and ${pct(a.negative_pct)} are complaints.`;
    };
    p.addEventListener("mouseenter", go); p.addEventListener("focus", go); p.addEventListener("click", go);
    p.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
}
function rangeViz(c, v) {
  const [lo, hi] = c.hype_ci || [null, null];
  if (lo == null) return "";
  const x = (p) => `${Math.max(0, Math.min(100, (p - 50) * 2))}%`;
  return `<div class="range" role="img" aria-label="${pct(c.hype)} positive, likely between ${Math.round(lo)} and ${Math.round(hi)}%. A typical product is ${pct(D.median)}.">
    <div class="track"><span class="axis"></span><span class="rband" style="left:${x(lo)};width:calc(${x(hi)} - ${x(lo)})"></span>
      <span class="med" style="left:${x(D.median)}" title="typical product"></span>
      <span class="pt" style="left:${x(c.hype)};background:${SHADE[v.key].col}"></span></div>
    <div class="lbls"><span>50% positive</span><span>100%</span></div>
    <p>${pct(c.hype)} of opinions are positive (likely ${Math.round(lo)}–${Math.round(hi)}%, 95% range). The blue line is a typical product, ${pct(D.median)}.</p>
  </div>`;
}

// ------------------------------------------------------------------ product page
// the verdict is a lipstick swatch, with a shade name
const SHADE = {
  buy: { name: "Worth-It Pink", col: "#E36888", hi: "#F7A8BE" },
  mixed: { name: "Mixed-Bag Butter", col: "#F2D88F", hi: "#FCF2D6" },
  skip: { name: "Think-Twice Tangerine", col: "#F08C21", hi: "#F9C089" },
  unknown: { name: "Not-Enough Nude", col: "#E5CFC6", hi: "#F6E9E4" },
};
function swatch(v) {
  const s = SHADE[v.key];
  return `<div class="swatch"><svg class="stroke" viewBox="0 0 600 170" aria-hidden="true">
      <defs><linearGradient id="sw" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${s.hi}"/><stop offset=".55" stop-color="${s.col}"/><stop offset="1" stop-color="${s.col}"/></linearGradient></defs>
      <path d="M18 96 C 30 40, 90 22, 170 30 C 260 38, 360 18, 470 26 C 540 31, 588 52, 584 92 C 580 132, 520 148, 440 140 C 330 130, 230 156, 130 148 C 60 142, 8 136, 18 96 Z" fill="url(#sw)" filter="url(#gouache)"/>
      <path d="M60 64 C 160 46, 330 50, 520 54" stroke="#fff" stroke-width="10" stroke-linecap="round" fill="none" opacity=".45"/>
    </svg>${jelly(v.word, v.key === "mixed" || v.key === "unknown" ? "buy" : "unknown", "shade")}</div>
    <p class="shade-name">Shade: <b>${s.name}</b></p>`;
}
const shopLinks = (name) => `<div class="shop-row"><span>Shop it:</span>
  <a class="btn shop" target="_blank" rel="noopener" href="https://www.google.com/search?tbm=shop&q=${enc(name)}">Google Shopping</a>
  <a class="btn shop" target="_blank" rel="noopener" href="https://www.nykaa.com/search/result/?q=${enc(name)}">Nykaa</a>
  <a class="btn shop" target="_blank" rel="noopener" href="https://www.amazon.in/s?k=${enc(name)}">Amazon.in</a></div>`;

// "should I buy it?": personal match from what the person cares about
const QUIZ = [["shade", "The shades"], ["texture", "Texture and finish"], ["longevity", "How long it lasts"], ["price", "Price and value"], ["skin", "Kind to my skin"], ["packaging", "Packaging and smell"]];
function aspectScore(c, key) { const a = c.aspects.find((x) => x.key === key); return a && a.mentions >= 5 ? a.positive_pct - a.negative_pct : null; }
function percentile(key, val) {
  const all = D.products.map((p) => aspectScore(p, key)).filter((v) => v != null);
  return all.length ? Math.round(100 * all.filter((v) => v < val).length / all.length) : 50;
}
function personalMatch(c, keys, skin, budget) {
  const weights = Object.fromEntries(keys.map((k) => [k, 2]));
  if (skin && skin !== "normal") weights.skin = (weights.skin || 0) + 1.5;
  if (budget === "budget") weights.price = (weights.price || 0) + 2;
  const reasons = [];
  let sum = 0, wsum = 0;
  for (const [k, w] of Object.entries(weights)) {
    const v = aspectScore(c, k);
    if (v == null) { reasons.push({ k, text: `Not enough talk about ${PHRASE[k]} to judge.`, good: null }); continue; }
    const p = percentile(k, v), a = c.aspects.find((x) => x.key === k);
    sum += w * p; wsum += w;
    reasons.push({ k, good: p >= 50, text: `${cap(PHRASE[k])}: ${pct(a.positive_pct)} praise, ${pct(a.negative_pct)} complaints. Better than ${p}% of products.` });
  }
  const overall = Math.round(100 * D.products.filter((p) => p.hype < c.hype).length / D.products.length);
  sum += overall; wsum += 1;
  return { score: Math.round(sum / wsum), reasons };
}
function quizHTML(c) {
  return `<section class="block quiz" id="quiz"><h2>Should <em>I</em> buy it?</h2>
    <p class="muted measure">Tell me what matters to you and I'll check the comments for exactly that.</p>
    <form id="quizform">
      <fieldset><legend>What matters most? Pick up to three.</legend><div class="opts">${QUIZ.map(([k, l]) => `<label><input type="checkbox" name="k" value="${k}"><span>${l}</span></label>`).join("")}</div></fieldset>
      <fieldset><legend>My skin is</legend><div class="opts">${["oily", "dry", "sensitive", "normal"].map((s) => `<label><input type="radio" name="skin" value="${s}"><span>${cap(s)}</span></label>`).join("")}</div></fieldset>
      <fieldset><legend>Budget</legend><div class="opts"><label><input type="radio" name="budget" value="budget"><span>Every rupee counts</span></label><label><input type="radio" name="budget" value="splurge"><span>Happy to splurge</span></label></div></fieldset>
      <div class="actions-row"><button class="btn gel" type="submit">Find my match</button></div>
    </form>
    <div class="result" id="quizres" hidden aria-live="polite"></div></section>`;
}
function wireQuiz(c) {
  const form = document.getElementById("quizform"), res = document.getElementById("quizres");
  if (!form) return;
  form.addEventListener("change", (e) => {
    const ticked = [...form.querySelectorAll('input[name="k"]:checked')];
    if (e.target.name === "k" && ticked.length > 3) e.target.checked = false;
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const keys = [...form.querySelectorAll('input[name="k"]:checked')].map((i) => i.value);
    const skin = form.querySelector('input[name="skin"]:checked')?.value, budget = form.querySelector('input[name="budget"]:checked')?.value;
    if (!keys.length && !skin && !budget) { res.hidden = false; res.innerHTML = `<p>Pick at least one thing you care about first.</p>`; return; }
    const { score, reasons } = personalMatch(c, keys, skin, budget);
    const good = score >= 65, ok = score >= 45;
    const col = good ? "#E36888" : ok ? "#E9B949" : "#F08C21", circ = 2 * Math.PI * 52;
    const dupe = c.dupes.map((d) => find(d.brand) || D.products.find((p) => p.name.toLowerCase().startsWith(d.brand.toLowerCase()))).find(Boolean);
    res.hidden = false;
    res.innerHTML = `<svg class="match" viewBox="0 0 120 120" role="img" aria-label="${score}% match">
        <circle cx="60" cy="60" r="52" fill="none" stroke="#F3E6DF" stroke-width="12"/>
        <circle cx="60" cy="60" r="52" fill="none" stroke="${col}" stroke-width="12" stroke-linecap="round" stroke-dasharray="${(circ * score / 100).toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 60 60)"/>
        <text x="60" y="68" text-anchor="middle" font-size="28" font-family="DM Serif Display, serif" fill="#4A1D31">${score}%</text></svg>
      <div><h3>${good ? "Good match for you" : ok ? "Could go either way" : "Probably not for you"}</h3>
        <ul>${reasons.map((r) => `<li>${r.good === true ? "♥ " : r.good === false ? "✕ " : ""}${esc(r.text)}</li>`).join("")}</ul>
        ${good ? shopLinks(c.name) : dupe && dupe.name !== c.name ? `<p style="margin:.8rem 0 0">People suggest <a href="#/p/${enc(dupe.name)}">${esc(dupe.name)}</a> instead.</p>` : ""}
        <p class="small muted" style="margin:.6rem 0 0">Each part compares this product with all ${D.products.length} others on what you picked, plus its overall love.</p></div>`;
  });
}

function topicsFor(c) {
  const rows = D.topics?.by_product?.[c.name];
  if (!rows?.length) return "";
  const byId = Object.fromEntries(D.topics.topics.map((t) => [t.id, t]));
  return `<section class="block"><h2>What else <em>comes up</em></h2>
    <p class="muted measure">Found by topic modelling, without telling it what to look for. Sorted by how much more this product's comments mention them than usual.</p>
    ${rows.filter((r) => byId[r.id]).map((r) => { const t = byId[r.id]; return `
    <div class="topic"><div><div class="chips">${t.words.map((w, i) => `<span class="chip ${i ? "soft" : ""}">${esc(w)}</span>`).join("")}</div>
      ${t.example ? `<blockquote>“${esc(t.example)}”</blockquote>` : ""}</div>
      <div class="nums"><b>${r.lift.toFixed(1)}×</b>more than usual, in ${pct(r.share)} of this product's comments</div></div>`; }).join("")}
  </section>`;
}
function timelineFor(c) {
  const T = c.timeline;
  if (!T?.enough) return "";
  const m = T.months, f = T.forecast, W = 860, H = 260, L = 40, R = 70, Tp = 16, B = 34;
  const vals = m.map((x) => x.hype).concat(f.hype);
  const lo = Math.max(0, Math.floor(Math.min(...vals) / 10) * 10 - 5), hi = Math.min(100, Math.ceil(Math.max(...vals) / 10) * 10 + 5);
  const x = (i) => L + (i / m.length) * (W - L - R), y = (v) => Tp + (1 - (v - lo) / (hi - lo)) * (H - Tp - B);
  const pts = m.map((p, i) => `${x(i).toFixed(1)},${y(p.hype).toFixed(1)}`).join(" ");
  const ma = m.map((p, i) => p.ma3 == null ? null : `${x(i).toFixed(1)},${y(p.ma3).toFixed(1)}`).filter(Boolean).join(" ");
  const ticks = [lo + 5, Math.round((lo + hi) / 2), hi - 5];
  const grid = ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(74,29,49,.1)"/><text x="${L - 6}" y="${y(v) + 4}" font-size="11" text-anchor="end" fill="#7D5563">${v}%</text>`).join("");
  const years = m.map((p, i) => p.month.endsWith("-01") || i === 0 ? `<text x="${x(i)}" y="${H - 10}" font-size="11" fill="#7D5563">${p.month.slice(0, 4)}</text>` : "").join("");
  const rt = T.runs_test, last = m[m.length - 1];
  const dirWord = { rising: "Rising", falling: "Cooling off", steady: "Steady" }[T.direction];
  return `<section class="block"><h2>Hype <em>over time</em></h2>
    <div class="sheet timeline6">
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Positive share by month, with a 3-month moving average and next month's forecast">
        ${grid}${years}
        <polyline points="${pts}" fill="none" stroke="#B9C9DF" stroke-width="2"/>
        ${m.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.hype)}" r="3.5" fill="#6698CC"><title>${p.month}: ${pct(p.hype)} positive, ${p.comments} comments</title></circle>`).join("")}
        <polyline points="${ma}" fill="none" stroke="#3E6EA3" stroke-width="3"/>
        <line x1="${x(m.length - 1)}" y1="${y(last.ma3 ?? last.hype)}" x2="${x(m.length)}" y2="${y(f.hype)}" stroke="#E36888" stroke-width="2.5" stroke-dasharray="5 4"/>
        <circle cx="${x(m.length)}" cy="${y(f.hype)}" r="7" fill="#E36888"><title>Forecast for ${f.month}: ${pct(f.hype)}</title></circle>
        <text x="${x(m.length) + 10}" y="${y(f.hype) + 4}" font-size="12" font-weight="700" fill="#B9426A">${pct(f.hype)}</text>
      </svg>
      <div class="legend" style="margin-top:.4rem"><span><i style="background:#6698CC"></i>each month</span><span><i style="background:#3E6EA3"></i>3-month moving average</span><span><i style="background:#E36888"></i>next month's forecast (Holt's exponential smoothing)</span></div>
    </div>
    <div class="ts-notes">
      <div><b>${dirWord}</b><span>Trend of ${f.trend_per_month > 0 ? "+" : ""}${f.trend_per_month} points a month. Forecast for ${f.month}: ${pct(f.hype)} positive.</span></div>
      ${rt ? `<div><b>${rt.random ? "Random ups and downs" : "Real streaks"}</b><span>Runs test: ${rt.runs} runs above or below the median, ${rt.expected} expected if random (z = ${rt.z}). ${rt.random ? "The monthly swings look like noise." : "Good and bad months cluster together, so the hype comes in waves."}</span></div>` : ""}
      <div><b>${m.length} months</b><span>Months with fewer than 15 comments are left out.</span></div>
    </div></section>`;
}
function meterRows(items, kind) {
  if (!items.length) return `<ul class="rows"><li class="empty">${kind === "pos" ? "No feature gets clear praise yet." : "No complaint comes up often."}</li></ul>`;
  return `<ul class="rows">${items.map((a) => { const v = kind === "pos" ? a.positive_pct : a.negative_pct; return `
    <li><div class="top-line">${esc(cap(PHRASE[a.key]))}<span>${pct(v)} ${kind === "pos" ? "praise" : "complaints"}</span></div>
    <div class="meter"><i style="width:${v}%;background:${kind === "pos" ? "#E36888" : "#F08C21"}"></i></div></li>`; }).join("")}</ul>`;
}
function flipCard(id, tone, title, stat, statLabel, back) {
  return `<button class="flip ${tone}" type="button" id="${id}" aria-expanded="false">
    <span class="face front"><small>${title}</small><b>${stat}</b><span>${statLabel}</span><i>Tap to see why</i></span>
    <span class="face back">${back}</span></button>`;
}
function productHTML(c, live = false) {
  const v = verdict(c), { pros, cons } = prosCons(c), so = c.sponsored_vs_organic || {}, s = c.sentiment_pct;
  const inBag = compareList().includes(c.name), canBag = D.all.includes(c);
  const quotes = [...c.loves.map((q) => ({ ...q, k: "pos" })), ...c.complaints.map((q) => ({ ...q, k: "neg" }))];
  const trust = so.Sponsored && so.Organic ? [["Sponsored or gifted videos", so.Sponsored.hype], ["Organic videos", so.Organic.hype]] : null;
  const list = (items, kind) => items.length ? `<ul>${items.map((a) => `<li>${esc(cap(PHRASE[a.key]))}<em>${pct(kind === "pos" ? a.positive_pct : a.negative_pct)}</em></li>`).join("")}</ul>` : `<p>${kind === "pos" ? "No feature gets clear praise yet." : "No complaint comes up often."}</p>`;
  const quoteOf = (k) => (k === "pos" ? c.loves : c.complaints)[0];
  const dupeList = c.dupes.length ? `<ul>${c.dupes.slice(0, 4).map((d) => `<li>${esc(d.brand)}<em>${d.mentions}×</em></li>`).join("")}</ul><a class="mini-link" data-shop="${esc(c.dupes[0].brand)}" href="https://www.google.com/search?tbm=shop&q=${enc(c.dupes[0].brand + " " + c.name.split(" ").slice(-2).join(" "))}" target="_blank" rel="noopener">Shop ${esc(c.dupes[0].brand)}</a>` : `<p>Nobody suggests an alternative yet.</p>`;
  return `<div class="wrap one">
  <a class="back" href="#/">Back to my vanity</a>
  <div class="hero-result">
    <p class="kicker">${fmt(c.comments)} comments on ${fmt(c.videos)} videos${live ? ", read just now" : ""}</p>
    <h1>${esc(c.name)}</h1>
    ${swatch(v)}
    <p class="why">${esc(summaryLine(c))} <b>${pct(c.hype)} of opinions are positive.</b></p>
    <div class="actions-row">
      ${canBag ? `<button class="btn line" id="cmp-btn" type="button" aria-pressed="${inBag}">${inBag ? "In my bag ♥" : "Add to my bag"}</button>` : ""}
      <a class="btn gel" href="#quiz">Is it right for me?</a>
    </div>
    ${shopLinks(c.name)}
  </div>

  <div class="flips">
    ${flipCard("f-love", "love", "What people love", pros[0] ? esc(cap(PHRASE[pros[0].key])) : "Nothing yet", pros[0] ? `${pct(pros[0].positive_pct)} praise` : "", `<small>Loved</small>${list(pros, "pos")}${quoteOf("pos") ? `<q>${esc(quoteOf("pos").text)}</q>` : ""}`)}
    ${flipCard("f-hate", "complain", "What they complain about", cons[0] ? esc(cap(PHRASE[cons[0].key])) : "Nothing big", cons[0] ? `${pct(cons[0].negative_pct)} complaints` : "no common complaint", `<small>Complaints</small>${list(cons, "neg")}${quoteOf("neg") ? `<q>${esc(quoteOf("neg").text)}</q>` : ""}`)}
    ${flipCard("f-dupe", "money", "Cheaper dupe", c.dupes[0] ? esc(c.dupes[0].brand) : "None yet", c.dupes[0] ? `suggested ${c.dupes[0].mentions}×` : "", `<small>People suggest</small>${dupeList}`)}
  </div>

  ${canBag || live ? quizHTML(c) : ""}

  <details class="data-drawer" id="drawer">
    <summary><span>Show me the data</span><small>flower chart, hype over time, topics, trust and real quotes</small></summary>
    <div class="drawer-body">
      <div class="two">
        <div class="sheet bloom-card"><h3>What people talk about</h3>${bloom(c)}</div>
        <div class="sheet tint-data"><h3>How sure is this?</h3>${rangeViz(c, v)}
          ${trust ? `<h3 style="margin-top:1.4rem">Can you trust the hype?</h3><ul class="rows">${trust.map(([k, x]) => `<li><div class="top-line">${k}<span>${pct(x)} positive</span></div><div class="meter"><i style="width:${x}%;background:#6698CC"></i></div></li>`).join("")}</ul>
          <p class="muted small">${so.Sponsored.hype - so.Organic.hype > 5 ? "Sponsored videos get warmer comments, so trust the organic number more." : so.Organic.hype - so.Sponsored.hype > 5 ? "Organic reviewers are even happier than sponsored ones." : "Sponsored and organic comments agree, which is a good sign."}</p>` : ""}
          <h3 style="margin-top:1.4rem">How everyone felt</h3>
          <div class="split" role="img" aria-label="${Object.entries(s).map(([k, x]) => `${k} ${pct(x)}`).join(", ")}">${Object.entries(s).map(([k, x]) => `<span style="width:${x}%;background:${COL[SENT[k]]}"></span>`).join("")}</div>
          <div class="legend">${Object.entries(s).map(([k, x]) => `<span><i style="background:${COL[SENT[k]]}"></i>${k.toLowerCase()} ${pct(x)}</span>`).join("")}</div></div>
      </div>
      ${timelineFor(c)}
      ${topicsFor(c)}
      ${quotes.length ? `<section class="block"><h2>In their <em>own words</em></h2><div class="quotes">${quotes.map((q, i) => `<figure class="quote ${q.k}" style="--t:${(rnd(i + 5) * 3 - 1.5).toFixed(1)}deg"><p>${esc(q.text)}</p><small>${q.k === "pos" ? "loved it" : "not a fan"}, ${fmt(q.likes)} likes</small></figure>`).join("")}</div></section>` : ""}
    </div>
  </details>
  </div>`;
}
function wireProduct(c) {
  fitJelly(); wireBloom(c); wireQuiz(c);
  setTimeout(() => { const sw = main.querySelector(".swatch"); if (sw) { const r = sw.getBoundingClientRect(); burst(r.left + r.width * .5, r.top + r.height * .45, 14); } }, 350);
  main.querySelectorAll(".flip").forEach((f) => f.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const on = f.getAttribute("aria-expanded") !== "true";
    f.setAttribute("aria-expanded", on); f.classList.toggle("flipped", on);
  }));
  main.querySelectorAll('a[href^="#quiz"], a[href^="#dupes"]').forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault(); document.getElementById(a.getAttribute("href").slice(1))?.scrollIntoView({ behavior: "smooth" });
  }));
  const b = document.getElementById("cmp-btn");
  if (b) b.addEventListener("click", () => {
    let l = compareList();
    if (l.includes(c.name)) l = l.filter((n) => n !== c.name);
    else l = [...l, c.name].slice(-12);
    store.set(l); updateCount();
    const on = l.includes(c.name);
    b.setAttribute("aria-pressed", on); b.textContent = on ? "In my bag ♥" : "Add to my bag";
  });
}
function product(name) {
  setNav("home");
  const c = find(name);
  if (c) { main.innerHTML = productHTML(c, !!D.live[name.toLowerCase()]); wireProduct(c); return; }
  liveAnalyse(name);
}

// ------------------------------------------------------------------ live analysis
// The engine sleeps when nobody uses it. We wake it as soon as someone opens the site,
// and if a check still fails while it's waking, we try once more before giving up.
const GRADIO = "https://cdn.jsdelivr.net/npm/@gradio/client/dist/index.min.js";
let enginePromise = null;
function engine() {
  if (!enginePromise) enginePromise = import(GRADIO).then(({ Client }) => Client.connect(window.UNFILTERED_SPACE))
    .catch((e) => { enginePromise = null; throw e; });
  return enginePromise;
}
function wakeEngine() { if (window.UNFILTERED_SPACE) engine().catch(() => { /* it'll retry on the real search */ }); }

async function liveAnalyse(name) {
  main.innerHTML = `<div class="state" role="status"><img class="wobble" src="logo.svg" alt="" width="320" height="50">
    <h1>${esc(name)}</h1><p>Not in the nightly list yet, so reading it live. Usually 15 to 30 seconds.</p>
    <ol class="progress" id="prog"><li>Finding recent review videos</li><li>Collecting comments</li><li>Cleaning out spam and bots</li><li>Reading each comment</li><li>Writing the verdict</li></ol>
    <p class="note" id="lnote" hidden></p></div>`;
  const steps = [...document.querySelectorAll("#prog li")];
  let k = 0; const tick = () => { steps.forEach((s, i) => { s.className = i < k ? "done" : i === k ? "on" : ""; }); if (k < steps.length - 1) k++; };
  tick(); const timer = setInterval(tick, 3500);
  const note = document.getElementById("lnote");
  const say = (t) => { if (note) { note.hidden = false; note.textContent = t; } };
  const slow = setTimeout(() => say("The engine was asleep and is waking up. The first check of the day can take a minute or two."), 20000);
  const stillHere = () => location.hash.includes(enc(name));
  const run = async () => {
    const app = await engine();
    const r = await app.predict("/check", { product: name });
    return typeof r.data[0] === "string" ? JSON.parse(r.data[0]) : r.data[0];
  };
  try {
    let data;
    try { data = await run(); }
    catch (first) {  // most often a cold start: wait, reconnect and try once more
      console.warn("live check failed once, retrying", first);
      if (!stillHere()) return;
      say("Still waking up the engine. Trying again…");
      enginePromise = null;
      await new Promise((r) => setTimeout(r, 8000));
      data = await run();
    }
    if (!stillHere()) return;
    if (data.error) { main.innerHTML = errorPage("Couldn't check that one", data.error, false); return; }
    const c = { ...data.card, kind: "product", name: data.card.name || name };
    D.live[name.toLowerCase()] = c;
    main.innerHTML = productHTML(c, true); wireProduct(c);
  } catch (err) {
    console.error(err);
    if (stillHere())
      main.innerHTML = errorPage("The live engine didn't answer", "It may be busy or waking up. Try again in a minute, or pick a product that's already analysed.");
  } finally { clearInterval(timer); clearTimeout(slow); }
}

// ------------------------------------------------------------------ my bag: wishlist + compare
function compare() {
  setNav("compare");
  const items = compareList().map(find).filter(Boolean);
  if (!items.length) {
    main.innerHTML = `<div class="state"><h1>Your bag is <em>empty</em></h1><p class="measure">Open a product and press Add to my bag. Everything you save stays here, ready to compare or shop.</p><div class="actions"><a class="btn gel" href="#/">Back to my vanity</a></div></div>`;
    return;
  }
  const chosen = (store.pick || items.slice(0, 3).map((c) => c.name)).filter((n) => items.some((c) => c.name === n));
  const cmp = items.filter((c) => chosen.includes(c.name)).slice(0, 3);
  const asp = (c, key) => { const a = c.aspects.find((x) => x.key === key); return a ? `${pct(a.positive_pct)} praise, ${pct(a.negative_pct)} complaints` : "–"; };
  main.innerHTML = `<div class="wrap page-head"><h1>My <em>bag</em></h1>
    <p class="lede">${items.length} saved. Tick up to three to compare them side by side.</p>
    <ul class="bag-list">${items.map((c, i) => { const v = verdict(c); return `
      <li class="sheet bag-item"><div class="mini">${painted(kindOf(c.name), ITEM_COL[i % 8][0], ITEM_COL[i % 8][1])}</div>
        <div><h3><a href="#/p/${enc(c.name)}">${esc(c.name)}</a></h3><p><span class="dot ${v.key}" style="margin-right:.35rem"></span>${v.label}, ${pct(c.hype)} positive. ${esc(summaryLine(c))}</p>${shopLinks(c.name)}</div>
        <div style="display:grid;gap:.5rem;justify-items:end"><label class="cmp-tick"><input type="checkbox" data-pick="${esc(c.name)}" ${chosen.includes(c.name) ? "checked" : ""}> Compare</label><button class="link-btn" data-rm="${esc(c.name)}" type="button">Remove</button></div></li>`; }).join("")}</ul>
    ${cmp.length > 1 ? `<section class="block"><h2>Side by <em>side</em></h2><div class="cmp-grid" style="--n:${cmp.length}">${cmp.map((c) => { const v = verdict(c), pc = prosCons(c); return `
      <div class="sheet cmp-col"><h2><a href="#/p/${enc(c.name)}">${esc(c.name)}</a></h2><p class="shade-name">Shade: <b>${SHADE[v.key].name}</b></p>
        <dl><dt>Positive</dt><dd>${pct(c.hype)} of opinions</dd>
          <dt>Top praise</dt><dd>${pc.pros[0] ? esc(cap(PHRASE[pc.pros[0].key])) : "–"}</dd>
          <dt>Top complaint</dt><dd>${pc.cons[0] ? esc(cap(PHRASE[pc.cons[0].key])) : "–"}</dd>
          <dt>Shades</dt><dd>${asp(c, "shade")}</dd><dt>Price</dt><dd>${asp(c, "price")}</dd><dt>Lasting</dt><dd>${asp(c, "longevity")}</dd>
          <dt>Dupes people suggest</dt><dd>${c.dupes.length ? c.dupes.slice(0, 3).map((d) => esc(d.brand)).join(", ") : "–"}</dd>
          <dt>Comments read</dt><dd>${fmt(c.comments)}</dd></dl></div>`; }).join("")}</div></section>` : ""}
  </div>`;
  main.querySelectorAll("[data-rm]").forEach((b) => b.addEventListener("click", () => { store.set(compareList().filter((n) => n !== b.dataset.rm)); updateCount(); compare(); }));
  main.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("change", () => {
    let p = [...main.querySelectorAll("[data-pick]:checked")].map((x) => x.dataset.pick);
    if (p.length > 3) { b.checked = false; p = p.filter((n) => n !== b.dataset.pick); }
    store.pick = p; compare();
  }));
}

// ------------------------------------------------------------------ findings
function barRows(rows) {
  return `<div class="bars">${rows.map((r) => `
    <div class="bar-row"><span>${esc(r.group)}</span>
      <div class="trk" role="img" aria-label="${esc(r.group)}: ${pct(r.hype)} positive${r.hype_ci?.[0] != null ? `, range ${Math.round(r.hype_ci[0])} to ${Math.round(r.hype_ci[1])}%` : ""}">
        <span class="fill" style="width:${r.hype}%"></span>
        ${r.hype_ci?.[0] != null ? `<span class="ci" style="left:${r.hype_ci[0]}%;width:${r.hype_ci[1] - r.hype_ci[0]}%"></span>` : ""}
      </div><span class="num">${pct(r.hype)} <span class="muted small">${fmt(r.comments)}</span></span></div>`).join("")}</div>`;
}
function verdictText(rows) {
  if (rows.length < 2) return "";
  const [a, b] = rows;
  const overlap = a.hype_ci && b.hype_ci && a.hype_ci[0] <= b.hype_ci[1] && b.hype_ci[0] <= a.hype_ci[1];
  return overlap ? "The ranges overlap, so this data can't show a real difference."
    : `The ranges don't overlap: comments under ${esc((a.hype > b.hype ? a : b).group.toLowerCase())} videos are clearly more positive.`;
}
function findings() {
  setNav("findings");
  const f = D.findings, topics = [...f.aspect_overall].sort((a, b) => b.mention_pct - a.mention_pct), mk = f.aspect_by_market;
  main.innerHTML = `<div class="wrap page-head">
  <p class="eyebrow">Statistics</p><h1>The <em>findings</em></h1>
  <p class="lede">Share of opinions that are positive, by how the video was made. The whiskers show a 95% range, worked out by resampling whole videos.</p>
  <section class="block"><h2>sponsored vs organic</h2>${barRows(f.sponsorship)}<p class="read">${verdictText(f.sponsorship)}</p>
    <table class="plain"><thead><tr><th>Videos</th><th>Talk about trust or ads</th><th>About the creator</th><th>About the product</th></tr></thead>
    <tbody>${f.sponsorship.map((g) => `<tr><td>${esc(g.group)}</td><td>${pct(g.trust_talk_pct)}</td><td>${pct(g.creator_talk_pct)}</td><td>${pct(g.product_talk_pct)}</td></tr>`).join("")}</tbody></table></section>
  <section class="block"><h2>influencer size</h2><p class="muted small">By the channel's subscribers.</p>${barRows(f.influencer_tier)}
    <table class="plain"><thead><tr><th>Channel size</th><th>About the creator</th><th>About the product</th><th>Questions</th></tr></thead>
    <tbody>${f.influencer_tier.map((g) => `<tr><td>${esc(g.group)}</td><td>${pct(g.creator_talk_pct)}</td><td>${pct(g.product_talk_pct)}</td><td>${pct(g.questions_pct)}</td></tr>`).join("")}</tbody></table></section>
  <section class="block"><h2>shorts vs long reviews</h2>${barRows(f.format)}<p class="read">${verdictText(f.format)}</p></section>
  <section class="block"><h2>indian vs global brands</h2>${barRows(f.market)}
    <table class="plain"><thead><tr><th>Topic</th><th>Indian brands</th><th>Global brands</th></tr></thead>
    <tbody>${topics.map((t) => `<tr><td>${esc(t.name)}</td><td>${pct(mk.India?.[t.key])}</td><td>${pct(mk.Global?.[t.key])}</td></tr>`).join("")}</tbody></table></section>
  <section class="block timeline"><h2>rhode, month by month</h2><p class="muted small measure">Positive share of opinions on Rhode videos. Months with fewer than 20 comments are left out.</p>${rhodeSVG()}</section>
  </div>`;
}
function rhodeSVG() {
  const m = D.rhode_timeline.months, ev = D.rhode_timeline.events;
  if (m.length < 2) return `<p class="muted">Not enough Rhode comments yet.</p>`;
  const W = 860, H = 270, L = 42, R = 16, T = 18, B = 40;
  const t0 = new Date(m[0].month + "-01").getTime(), t1 = new Date(m[m.length - 1].month + "-01").getTime();
  const x = (d) => L + ((new Date(d).getTime() - t0) / (t1 - t0 || 1)) * (W - L - R);
  const y = (v) => T + (1 - (v - 50) / 50) * (H - T - B);
  const grid = [50, 75, 100].map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#EFDCD3"/><text x="${L - 6}" y="${y(v) + 4}" font-size="11" text-anchor="end" fill="#7D5563">${v}%</text>`).join("");
  const years = [...new Set(m.map((p) => p.month.slice(0, 4)))].map((yr) => { const xx = x(`${yr}-01-01`); return xx >= L ? `<text x="${xx}" y="${H - 14}" font-size="11" fill="#7D5563">${yr}</text>` : ""; }).join("");
  const events = ev.filter((e) => new Date(e.date) >= new Date(t0) && new Date(e.date) <= new Date(t1)).map((e, i) => {
    const xx = x(e.date); return `<line x1="${xx}" x2="${xx}" y1="${T}" y2="${H - B}" stroke="#E36888" stroke-dasharray="4 3"/><text x="${xx + 5}" y="${T + 12 + i * 15}" font-size="11" fill="#B9426A">${esc(e.label)}</text>`; }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rhode positive share by month">${grid}${years}${events}
    <polyline points="${m.map((p) => `${x(p.month + "-01").toFixed(1)},${y(p.hype).toFixed(1)}`).join(" ")}" fill="none" stroke="#6698CC" stroke-width="3"/>
    ${m.map((p) => `<circle cx="${x(p.month + "-01")}" cy="${y(p.hype)}" r="${Math.min(7, 2.5 + p.comments / 60)}" fill="#fff" stroke="#3E6EA3" stroke-width="2"><title>${p.month}: ${pct(p.hype)} positive, ${p.comments} comments</title></circle>`).join("")}</svg>`;
}

// ------------------------------------------------------------------ topics page
function topicsPage() {
  setNav("topics");
  const T = D.topics;
  if (!T?.topics?.length) { main.innerHTML = errorPage("Topics aren't ready yet", "They're built by the nightly update. Check back tomorrow.", false); return; }
  main.innerHTML = `<div class="wrap page-head">
  <p class="eyebrow">Topic modelling</p><h1>The <em>topics</em></h1>
  <p class="lede">The patterns in “what people love” only find what I thought to look for. These ${T.topics.length} topics were found by the model on its own, from ${fmt(T.docs)} comments.</p>
  <p class="muted small">Method: ${esc(T.method)}.</p>
  <section class="block">
    ${T.topics.map((t) => { const neutral = Math.max(0, 100 - (t.positive_pct || 0) - (t.negative_pct || 0)); return `
    <div class="topic"><div><div class="chips">${t.words.map((w, i) => `<span class="chip ${i ? "soft" : ""}">${esc(w)}</span>`).join("")}</div>
      ${t.example ? `<blockquote>“${esc(t.example)}”</blockquote>` : ""}
      ${t.top_products?.length ? `<p class="small muted" style="margin:.5rem 0 0">Most common on ${t.top_products.map((p) => `<a href="#/p/${enc(p)}">${esc(p)}</a>`).join(", ")}</p>` : ""}</div>
      <div class="nums"><b>${pct(t.share)}</b>of comments, ${fmt(t.size)} in all
        <div class="tilt" role="img" aria-label="${pct(t.positive_pct)} positive, ${pct(t.negative_pct)} negative"><span style="width:${t.positive_pct}%;background:${COL.pos}"></span><span style="width:${neutral}%;background:${COL.mix}"></span><span style="width:${t.negative_pct}%;background:${COL.neg}"></span></div>
        <span class="small">${pct(t.positive_pct)} positive, ${pct(t.negative_pct)} negative</span></div></div>`; }).join("")}
  </section></div>`;
}


// ------------------------------------------------------------------ brand map (graph analysis)
const COMM_COL = ["#E36888", "#6698CC", "#B4B534", "#F08C21", "#C9A84A", "#B9426A", "#8FB3DC"];
function mapPage() {
  setNav("map");
  const G = D.graph;
  if (!G?.nodes?.length) { main.innerHTML = errorPage("The brand map isn't ready yet", "It's built by the nightly update. Check back tomorrow.", false); return; }
  const W = 760, H = 680, pad = 60;
  const X = (n) => pad + n.x * (W - 2 * pad), Y = (n) => pad + n.y * (H - 2 * pad);
  const byId = Object.fromEntries(G.nodes.map((n) => [n.id, n]));
  const maxPR = Math.max(...G.nodes.map((n) => n.pagerank)), maxW = Math.max(...G.edges.map((e) => e.weight));
  const best = G.history.reduce((a, b) => (b.modularity > a.modularity ? b : a), G.history[0]);
  main.innerHTML = `<div class="wrap page-head">
  <p class="eyebrow">Graph analysis</p><h1>Brand <em>map</em></h1>
  <p class="lede">Which brands do people mention in the same breath? Each line joins two brands that often come up in the same comment. Lines count double when the comment is about dupes.</p>
  <div class="map-wrap">
    <div class="sheet" style="padding:.6rem"><svg class="netmap" id="net" viewBox="0 0 ${W} ${H}" role="group" aria-label="Brand network. Tab through the brands to read about each one.">
      ${G.edges.map((e) => `<line data-a="${esc(e.source)}" data-b="${esc(e.target)}" x1="${X(byId[e.source])}" y1="${Y(byId[e.source])}" x2="${X(byId[e.target])}" y2="${Y(byId[e.target])}" stroke-width="${(1 + 4 * e.weight / maxW).toFixed(1)}" opacity=".55"/>`).join("")}
      ${G.nodes.map((n) => { const r = 8 + 22 * Math.sqrt(n.pagerank / maxPR); return `<g class="node" tabindex="0" role="button" data-id="${esc(n.id)}" aria-label="${esc(n.id)}">
        <circle cx="${X(n)}" cy="${Y(n)}" r="${r.toFixed(1)}" fill="${COMM_COL[n.community % COMM_COL.length]}" stroke="#FFFDF9" stroke-width="2.5"/>
        <text x="${X(n)}" y="${(Y(n) + r + 13).toFixed(1)}" text-anchor="middle">${esc(n.id)}</text></g>`; }).join("")}
    </svg></div>
    <div>
      <div class="sheet map-read" id="mapread"><b style="font:1.6rem var(--display)">Tap a brand</b><p style="margin:.3rem 0 0">to see its community, who it's compared with, and how central it is.</p></div>
      <h3>${G.communities.length} communities</h3>
      <ul class="comm-list">${G.communities.map((cm) => `<li><b><i class="sw" style="background:${COMM_COL[cm.id % COMM_COL.length]}"></i>${esc(cm.label)}</b><p>${cm.members.map(esc).join(", ")}</p></li>`).join("")}</ul>
    </div>
  </div>
  <section class="block two">
    <div class="sheet tint-data"><h2>Bridge <em>brands</em></h2><p>Highest betweenness centrality: the brands that link one community to another, so comments about them pull in the rest of the beauty world.</p>
      <ul class="rows">${G.bridges.map((b) => `<li><div class="top-line">${esc(b)}<span>betweenness ${byId[b].betweenness.toFixed(2)}</span></div></li>`).join("")}</ul></div>
    <div class="sheet tint-data"><h2>Most <em>compared</em></h2><p>Highest PageRank: the brands that the most strongly linked brands point back to.</p>
      <ul class="rows">${G.most_compared.map((b) => `<li><div class="top-line">${esc(b)}<span>PageRank ${byId[b].pagerank.toFixed(3)}</span></div></li>`).join("")}</ul></div>
  </section>
  <section class="block"><h2>How the communities <em>were found</em></h2>
    <p class="measure">Girvan–Newman: find the link with the highest edge betweenness (the one most shortest paths run through), remove it, recompute, repeat. The graph splits into more and more communities. Each split is scored by modularity (how much denser the links are inside communities than chance), and the best one is kept: <b>${best.communities} communities, modularity ${best.modularity}</b>.</p>
    <div class="sheet" style="max-width:40rem">
      <div class="modbars" role="img" aria-label="Modularity for each number of communities">${G.history.map((h) => `<i class="${h.communities === best.communities ? "best" : ""}" style="height:${Math.max(4, h.modularity * 140)}px" title="${h.communities} communities: modularity ${h.modularity}"></i>`).join("")}</div>
      <div class="legend" style="justify-content:space-between"><span>${G.history[0].communities} communities</span><span>${G.history[G.history.length - 1].communities}</span></div>
    </div>
    <p class="muted small measure">Links use cosine strength (co-mentions divided by the square root of each brand's mentions) so a brand mentioned everywhere doesn't link to everything, and each brand keeps its 4 strongest links.</p>
  </section></div>`;
  const svg = document.getElementById("net"), read = document.getElementById("mapread");
  const nbrs = (id) => G.edges.filter((e) => e.source === id || e.target === id).sort((a, b) => b.co - a.co);
  const pick = (id) => {
    const n = byId[id], ns = nbrs(id), cm = G.communities[n.community];
    svg.classList.add("dim");
    svg.querySelectorAll(".node").forEach((g) => { g.classList.toggle("on", g.dataset.id === id); g.classList.toggle("nb", ns.some((e) => e.source === g.dataset.id || e.target === g.dataset.id)); });
    svg.querySelectorAll("line").forEach((l) => l.classList.toggle("on", l.dataset.a === id || l.dataset.b === id));
    const card = find(id) || D.brands.find((b) => b.name.toLowerCase().startsWith(id.toLowerCase().split(" ")[0]));
    read.innerHTML = `<b style="font:1.9rem var(--display)">${esc(id)}</b>
      <p style="margin:.3rem 0"><i class="sw" style="background:${COMM_COL[n.community % COMM_COL.length]}"></i>${esc(cm.label)}. Mentioned in ${fmt(n.mentions)} comments.</p>
      <p class="small" style="margin:.2rem 0">Most often with ${ns.slice(0, 3).map((e) => esc(e.source === id ? e.target : e.source)).join(", ")}.</p>
      <p class="small muted" style="margin:.2rem 0">Betweenness ${n.betweenness.toFixed(2)}, PageRank ${n.pagerank.toFixed(3)}.</p>
      ${card ? `<a class="small" href="#/p/${enc(card.name)}">See the verdict for ${esc(card.name)}</a>` : ""}`;
  };
  svg.querySelectorAll(".node").forEach((g) => {
    g.addEventListener("click", () => pick(g.dataset.id));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(g.dataset.id); } });
  });
}

// ------------------------------------------------------------------ method + model card
function modelCard() {
  const MC = D.card;
  if (!MC?.cards) return "";
  const c = MC.cards.test || MC.cards.dev;
  const max = Math.max(...c.matrix.flat(), 1);
  const cell = (n, diag) => { const a = n / max; return `<span class="c${diag ? " diag" : ""}" style="background:rgba(102,152,204,${(0.1 + 0.85 * a).toFixed(2)});color:${a > 0.55 ? "#fff" : "#4A1F2E"}">${n}</span>`; };
  const x = (v) => `${Math.max(0, Math.min(100, (v - 40) * 2.5))}%`;
  return `<section class="block"><h2>how accurate is it?</h2>
    <p class="measure">I labelled ${(MC.headline.dev_labels || 0) + (MC.headline.test_labels || 0)} comments by hand. ${MC.headline.dev_labels} were used to choose the model and ${MC.headline.test_labels} were kept unseen until the end, for an honest score.</p>
    <div class="stats" style="margin-top:1.5rem">
      <div class="stat"><b>${pct(MC.headline.roberta_test_acc_3class)}</b><span>right on positive / negative / other</span></div>
      <div class="stat"><b>${pct(MC.headline.roberta_test_acc_4class)}</b><span>right on all four labels (${MC.headline.roberta_test_ci_4class?.join("–")}%)</span></div>
      <div class="stat"><b>${pct(MC.headline.baseline_test_acc_4class)}</b><span>word-list baseline, for comparison</span></div>
    </div>
  </section>
  <section class="block two">
    <div><h3>where the model gets confused</h3>
      <div class="matrix" role="table" aria-label="Confusion matrix: rows are my label, columns are the model's">
        <span class="h"></span>${c.classes.map((k) => `<span class="h">model: ${k.toLowerCase()}</span>`).join("")}
        ${c.classes.map((k, i) => `<span class="rh">me: ${k.toLowerCase()}</span>${c.matrix[i].map((n, j) => cell(n, i === j)).join("")}`).join("")}
      </div>
      <p class="cap">Outlined squares are right answers. ${c.split === "dev" ? `This preview uses the ${c.n} dev labels. The test set version appears after the next model check runs.` : `${c.n} unseen test comments.`} Most mistakes are “Mixed” comments read as one-sided.</p></div>
    <div><h3>per label</h3><ul class="rows">${c.per_class.map((p) => `<li><div class="top-line">${p.label}<span>F1 ${p.f1}, ${p.support} comments</span></div><div class="meter"><i style="width:${p.f1}%;background:#6698CC"></i></div></li>`).join("")}</ul>
      <h3 style="margin-top:2rem">by language</h3><ul class="rows">${c.by_language.map((l) => `<li><div class="top-line">${l.group}<span>${pct(l.model)} right, ${l.n} comments</span></div><div class="meter"><i style="width:${l.model}%;background:#6698CC"></i></div></li>`).join("")}</ul>
      <p class="cap">RoBERTa was trained on English tweets, so Hinglish is harder. With this few Hinglish labels the gap is a hint, not proof.</p></div>
  </section>
  <section class="block two">
    <div><h3>mistakes, up close</h3><ul class="mistakes">${c.examples.map((e) => `<li><p>“${esc(e.text)}”</p><span>I said ${e.human.toLowerCase()}, the model said ${e.model.toLowerCase()}</span></li>`).join("")}</ul></div>
    <div><h3>why the test set matters</h3>
      <p class="muted">The compressed model looked best on the dev set, then dropped on unseen comments. Choosing by the dev score alone would have picked the worse model.</p>
      <div class="dvt" role="img" aria-label="Four-label accuracy on dev and test for each model">${MC.dev_vs_test.map((r) => `<span>${esc(r.model)}</span>
        <div class="pair"><span class="ln" style="left:${x(Math.min(r.dev, r.test))};width:calc(${x(Math.max(r.dev, r.test))} - ${x(Math.min(r.dev, r.test))})"></span>
          <i style="left:${x(r.dev)};background:${COL.neu};box-shadow:inset 0 0 0 2px #E8AEC0" title="dev ${r.dev}%"></i><i style="left:${x(r.test)};background:${COL.pos}" title="test ${r.test}%"></i></div>`).join("")}</div>
      <div class="legend" style="margin-top:.6rem"><span><i style="background:${COL.neu};box-shadow:inset 0 0 0 2px #E8AEC0"></i>dev</span><span><i style="background:${COL.pos}"></i>test</span><span>scale 40–80%</span></div></div>
  </section>`;
}
async function method() {
  setNav("method");
  let log = [];
  try { log = (await (await fetch("data/cleaning_log.csv")).text()).trim().split("\n").slice(1).map((l) => l.split(",")); } catch { /* optional */ }
  main.innerHTML = `<div class="wrap page-head">
  <p class="eyebrow">Machine learning</p><h1>How it <em>works</em></h1>
  <p class="lede">Every night a pipeline collects fresh comments, cleans them, reads them with a language model and rebuilds this site.</p>
  <section class="block"><h2>the pipeline</h2><ol class="steps">
    <li><b>Collect.</b> The official YouTube Data API finds recent review videos for each product and pulls their top comments. Usernames are never stored.</li>
    <li><b>Clean.</b> Spam, promo links and engagement bots are removed, emails and handles are masked, and each comment's language is detected: English, Hinglish (including Marathi) or Hindi.</li>
    <li><b>Read the feeling.</b> A pretrained RoBERTa model, trained on social-media posts, labels each comment positive, negative, neutral or mixed.</li>
    <li><b>Find the topics.</b> English and Hinglish patterns tag shade, price, texture, wear, skin, packaging, dupes, the creator and sponsorship. Topic modelling then finds the themes nobody listed.</li>
    <li><b>Give a verdict.</b> A product's share of positive opinions, with a 95% range from resampling whole videos, is compared with every other product.</li>
  </ol></section>
  ${modelCard()}
  ${log.length ? `<section class="block"><h2>what cleaning removed</h2><table class="plain"><tbody>${log.map((r) => `<tr><td>${esc(r[0])}</td><td class="num">${fmt(r[1])}</td></tr>`).join("")}</tbody></table></section>` : ""}
  <section class="block"><h2>limits</h2><ul class="steps">
    <li>It shows what YouTube commenters say, not how good a product is. Fans and critics comment more than most buyers.</li>
    <li>A verdict sums up opinions. It isn't shopping advice.</li>
    <li>Instagram and TikTok don't offer comments through their official APIs, so only YouTube is used.</li>
    <li>Raw comments are fetched fresh and not kept, in line with YouTube's API rules. Only totals and short anonymous quotes are published.</li>
  </ul></section></div>`;
}


// ------------------------------------------------------------------ the lab: all the data science, one tab at a time
const LAB_TABS = [["map", "Brand map"], ["topics", "Topics"], ["findings", "Findings"], ["method", "Accuracy"]];
async function lab(tab = "map") {
  if (!LAB_TABS.some(([k]) => k === tab)) tab = "map";
  await ({ map: mapPage, topics: topicsPage, findings, method })[tab]();
  setNav("lab");
  const head = main.querySelector(".page-head");
  head.insertAdjacentHTML("afterbegin", `<div class="lab-head"><p class="eyebrow">The lab</p>
    <div class="tabs" role="tablist" aria-label="Lab sections">${LAB_TABS.map(([k, l]) => `<a role="tab" href="#/lab/${k}" aria-selected="${k === tab}" ${k === tab ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</div></div>`);
  head.querySelectorAll(":scope > .eyebrow").forEach((e) => e.remove());
}


// ------------------------------------------------------------------ glitter
// A few soft twinkles scattered around the page, and a little burst of sparkles wherever you tap.
const SPARK = '<svg viewBox="0 0 24 24"><path d="M12 0C13 7 17 11 24 12 17 13 13 17 12 24 11 17 7 13 0 12 7 11 11 7 12 0Z" fill="currentColor"/></svg>';
const GLIT_COL = ["#E9C46A", "#F4A3BA", "#FFFFFF", "#E36888", "#F2D88F"];
function scatterGlitter() {
  const g = document.getElementById("glitter");
  if (!g) return;
  const n = window.innerWidth < 700 ? 10 : 22;
  g.innerHTML = Array.from({ length: n }, (_, i) => {
    const x = rnd(i * 3 + 1) * 100, y = rnd(i * 7 + 2) * 100, sz = 7 + rnd(i + 9) * 11;
    return `<span class="sparkle" style="left:${x.toFixed(1)}%;top:${y.toFixed(1)}%;--s:${sz.toFixed(0)}px;--c:${GLIT_COL[i % GLIT_COL.length]};--d:${(3 + rnd(i + 4) * 4).toFixed(1)}s;--delay:${(rnd(i + 6) * 5).toFixed(1)}s">${SPARK}</span>`;
  }).join("");
}
function burst(x, y, count = 9) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (let i = 0; i < count; i++) {
    const a = (Math.PI * 2 * i) / count + Math.random() * .5, d = 28 + Math.random() * 34;
    const el = document.createElement("span");
    el.className = "burst";
    el.style.cssText = `left:${x}px;top:${y}px;--x:${(Math.cos(a) * d).toFixed(0)}px;--y:${(Math.sin(a) * d).toFixed(0)}px;--c:${GLIT_COL[i % GLIT_COL.length]}`;
    el.innerHTML = SPARK;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 800);
  }
}
document.addEventListener("pointerdown", (e) => {
  if (e.target.closest("a, button, .gt, .petal, .item, .flip, label")) burst(e.clientX, e.clientY);
});
scatterGlitter();

// ------------------------------------------------------------------ router
function route() {
  const parts = (location.hash.slice(1) || "/").split("?")[0].split("/").filter(Boolean);
  window.scrollTo(0, 0);
  if (parts[0] === "p" || parts[0] === "card") product(decodeURIComponent(parts.slice(1).join("/")));
  else if (parts[0] === "compare" || parts[0] === "bag") compare();
  else if (parts[0] === "lab") lab(parts[1]);
  else if (["findings", "topics", "map", "method"].includes(parts[0])) lab(parts[0]);
  else if (parts.length) { setNav(""); main.innerHTML = errorPage("This page doesn't exist", "The link may be old. Search for a product instead.", false); }
  else home();
  main.focus({ preventScroll: true });
}
const splash = document.getElementById("splash");
let seen = false; try { seen = sessionStorage.getItem("unf-splash") === "1"; sessionStorage.setItem("unf-splash", "1"); } catch { /* storage blocked */ }
const lines = ["opening my vanity…", "reading the comments…", "swatching the shades…", "almost ready…"];
let li = 0; const lineTimer = setInterval(() => { const el = document.getElementById("splash-line"); if (el) el.textContent = lines[Math.min(++li, lines.length - 1)]; }, 700);
const minWait = new Promise((r) => setTimeout(r, seen ? 500 : 2200));
const hideSplash = () => { clearInterval(lineTimer); if (splash) { splash.classList.add("open"); setTimeout(() => splash.remove(), 1800); } };
Promise.all([load(), minWait]).then(() => { window.addEventListener("hashchange", route); route(); hideSplash(); setTimeout(wakeEngine, 1500); })
  .catch((e) => { console.error(e); hideSplash(); main.innerHTML = errorPage("Couldn't load the data", "Refresh the page. If it keeps happening, the nightly update may still be running."); });
