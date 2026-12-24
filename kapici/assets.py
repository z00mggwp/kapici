"""Panelin stil ve betik dosyaları (dışarıdan hiçbir şey yüklenmez)."""

CSS = """
:root{--bg:#f4f5f7;--card:#fff;--text:#16191d;--dim:#59616b;--line:#dde1e6;
--accent:#1457c4;--ok:#0f6b32;--okbg:#e2f3e8;--bad:#a31d1d;--badbg:#fbe7e7}
@media(prefers-color-scheme:dark){:root{--bg:#101215;--card:#1a1d21;--text:#eceef1;
--dim:#a2aab4;--line:#2d3238;--accent:#7fb0ff;--ok:#7fd8a0;--okbg:#16321f;--bad:#ff9c9c;
--badbg:#3a1b1b}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,sans-serif}
header{display:flex;flex-wrap:wrap;align-items:center;gap:.25rem 1.25rem;padding:.7rem 1rem;
background:var(--card);border-bottom:1px solid var(--line)}
header b{font-size:1.15rem}header a{color:var(--dim);text-decoration:none;padding:.3rem 0}
header a.on{color:var(--text);border-bottom:2px solid var(--accent)}header form{margin-left:auto}
main{max-width:72rem;margin:0 auto;padding:1rem}
h2{font-size:1rem;margin:1.5rem 0 .5rem}h2:first-child{margin-top:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.8rem}
.cameras{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(min(26rem,100%),1fr))}
.view{position:relative;background:#000;border-radius:6px;overflow:hidden;aspect-ratio:3/2;
max-height:56vh;width:100%}
.view img{width:100%;height:100%;object-fit:contain;display:block}
.view p{position:absolute;inset:0;margin:0;display:grid;place-content:center;color:#c9ced4}
.view img[hidden],.view p[hidden]{display:none}
.title{display:flex;justify-content:space-between;align-items:center;gap:.5rem;
margin-bottom:.5rem;flex-wrap:wrap}
.seen{display:flex;flex-wrap:wrap;align-items:center;gap:.6rem;margin-top:.6rem;min-height:2.4rem}
.plate{display:inline-flex;align-items:stretch;border:1.5px solid #222;border-radius:4px;
background:#fff;color:#111;font:700 1rem ui-monospace,Consolas,monospace;white-space:nowrap}
.plate::before{content:"TR";background:#003ca5;color:#fff;font:700 .55rem system-ui;
display:flex;align-items:flex-end;padding:0 .2rem .15rem;border-radius:2px 0 0 2px}
.plate.other::before{content:"";padding:0 .15rem}
.plate span{padding:.1rem .45rem}
.tag{display:inline-block;border-radius:4px;padding:.05rem .45rem;font-size:.85rem}
.ok{background:var(--okbg);color:var(--ok)}.bad{background:var(--badbg);color:var(--bad)}
.dim{color:var(--dim)}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse}
td,th{text-align:left;padding:.45rem .5rem;border-bottom:1px solid var(--line);
white-space:nowrap}th{color:var(--dim);font-weight:500;font-size:.85rem}
tr:last-child td{border-bottom:0}
input,button{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);
border-radius:6px;padding:.45rem .65rem}
button{cursor:pointer}button.main{background:var(--accent);border-color:var(--accent);
color:var(--card);font-weight:600}
.row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center}
main>form.row{margin-bottom:.6rem}
textarea{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);
border-radius:6px;padding:.45rem .65rem;width:100%;margin:.5rem 0}
details{margin:.6rem 0}summary{cursor:pointer;color:var(--dim)}details .row{margin-top:.5rem}
form.card>button{margin-top:.6rem}.msg{margin:0 0 1rem}a{color:var(--accent)}
.login{max-width:21rem;margin:12vh auto}.login input,.login button{width:100%;margin-top:.5rem}
"""

JS = r"""
"use strict";
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const plate = (item) => {
  const node = el("span", undefined, item.turkish ? "plate" : "plate other");
  node.append(el("span", item.shown));
  return node;
};
const who = (item) =>
  [item.flat && "Daire " + item.flat, item.name].filter(Boolean).join(" · ");
const tag = (item) => el("span", item.label, "tag " + (item.good ? "ok" : "bad"));
const register = (item) => {
  const link = el("a", "Kaydet");
  link.href = "/sakinler?plaka=" + encodeURIComponent(item.plate);
  return link;
};
// Aynı veri yeniden çizilmez; yoksa düğmeye basarken düğme değişir.
const drawn = new WeakMap();
const changed = (box, data) => {
  const key = JSON.stringify(data);
  if (drawn.get(box) === key) return false;
  drawn.set(box, key);
  return true;
};
const guest = (item) => {
  const button = el("button", "Bugün için izin ver");
  button.type = "button";
  button.addEventListener("click", async () => {
    const flat = prompt(item.shown + " bugün girebilecek. Hangi daireye? (boş olabilir)", "");
    if (flat === null) return;
    const token = document.querySelector("[data-token]").dataset.token;
    const reply = await fetch("/misafir", {
      method: "POST",
      body: new URLSearchParams({ token, plaka: item.plate, daire: flat }),
    });
    if (!reply.ok) alert("Kaydedilemedi: sayfayı yenileyip tekrar deneyin.");
  });
  return button;
};
const table = (box, headers, rows) => {
  if (!rows.length) { box.replaceChildren(el("p", "Henüz kayıt yok.", "dim")); return; }
  const t = el("table"), head = el("tr");
  headers.forEach((h) => head.append(el("th", h)));
  t.append(head);
  rows.forEach((cells) => {
    const tr = el("tr");
    cells.forEach((cell) => { const td = el("td"); td.append(cell); tr.append(td); });
    t.append(tr);
  });
  box.replaceChildren(t);
};

document.querySelectorAll("form[data-confirm]").forEach((form) =>
  form.addEventListener("submit", (event) => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
  }));

document.querySelectorAll("input[data-into]").forEach((input) =>
  input.addEventListener("change", async () => {
    const data = await input.files[0].arrayBuffer();
    let text;
    try { text = new TextDecoder("utf-8", { fatal: true }).decode(data); }
    catch { text = new TextDecoder("windows-1254").decode(data); } // Türkçe Excel
    document.getElementById(input.dataset.into).value = text;
  }));

// Kamera görüntüsü: bir kare gelmeden yenisi istenmez.
document.querySelectorAll(".view").forEach((view) => {
  const img = view.querySelector("img"), note = view.querySelector("p");
  const next = (ms) => setTimeout(() => {
    img.src = "/kare?k=" + view.dataset.camera + "&t=" + Date.now();
  }, ms);
  img.addEventListener("load", () => { img.hidden = false; note.hidden = true; next(250); });
  img.addEventListener("error", () => { img.hidden = true; note.hidden = false; next(2000); });
  next(0);
});

const events = document.getElementById("events");
if (events) {
  const refresh = async () => {
    try {
      const reply = await fetch("/durum.json", { cache: "no-store" });
      if (reply.status === 401) { location.href = "/giris"; return; }
      const data = await reply.json();
      data.cameras.forEach((camera, index) => {
        const box = document.getElementById("seen" + index);
        if (!changed(box, [camera.online, camera.seen])) return;
        const parts = camera.seen.flatMap((s) => {
          const row = el("span", undefined, "row");
          row.append(plate(s), tag(s));
          if (who(s)) row.append(el("strong", who(s)));
          if (!s.good && s.refusal !== "saat_disi") row.append(guest(s));
          if (!s.registered) row.append(register(s));
          return [row];
        });
        box.replaceChildren(...(parts.length ? parts
          : [el("span", camera.online ? "Görüntüde plaka yok" : "Kamera bağlı değil", "dim")]));
      });
      const columns = ["Zaman", "Plaka", "Kim", "Kamera", "Sonuç", ""];
      if (changed(events, data.events)) table(events, columns, data.events.map((e) => [
        e.when, e.plate ? plate(e) : "-", who(e) || "-",
        e.camera + " (" + e.direction + ")", tag(e),
        e.plate && !e.registered ? register(e) : ""]));
      const inside = document.getElementById("inside");
      if (changed(inside, data.inside)) table(inside, ["Plaka", "Kim", "Giriş"],
        data.inside.map((e) => [plate(e), who(e) || "-", e.when]));
      document.getElementById("count").textContent = data.inside.length;
      document.getElementById("stale").hidden = true;
    } catch {
      document.getElementById("stale").hidden = false;
    }
    setTimeout(refresh, 1000);
  };
  refresh();
}
"""
