/* Bäckerei-Monitor Nord – Dashboard (statisch, liest data/lage.json) */
"use strict";

const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const AMPEL = [{ label: "stabil", ico: "–" }, { label: "leicht", ico: "!" }, { label: "deutlich", ico: "▲" }, { label: "stark", ico: "‼" }];
const S = { lage: null, typ: "filialist", preise: {}, karte: null, charts: {} };
const root = document.querySelector(".viz-root");
const css = (v) => getComputedStyle(root).getPropertyValue(v).trim();
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fett = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
const zahl = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : Number(v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 1) => (v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${zahl(Math.abs(v), d)} %`);
const pp = (v) => (v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${zahl(Math.abs(v), 1)}`);
const datum = (iso) => (iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("de-DE") : "–");
const mText = (m) => (m ? `${MONATE[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}` : "–");
const ampel = (s) => (s == null ? '<span class="klein">keine Daten</span>'
  : `<span class="status st${s}"><span class="ico" aria-hidden="true">${AMPEL[s].ico}</span>${AMPEL[s].label}</span>`);
const typ = () => S.lage.typen.find((t) => t.id === S.typ);

async function start() {
  try {
    const r = await fetch(`data/lage.json?t=${Date.now()}`);
    if (!r.ok) throw new Error(r.status);
    S.lage = await r.json();
  } catch (e) {
    $("headline").textContent = "Noch keine Daten – der erste Lauf des Workflows „Bäckerei-Monitor Nord“ steht aus.";
    return;
  }
  S.lage.typen.forEach((t) => (S.preise[t.id] = { b: t.broetchen_preis_eur, k: t.brot_preis_eur_kg }));
  renderSummary();
  renderTypen();
  renderFrueh();
  renderFristen();
  renderStandorte();
  renderInsolvenzen();
  renderAnhang();
  renderTyp();
}

function renderSummary() {
  const L = S.lage, lb = L.lagebild;
  $("stand").textContent = `Datenstand ${mText(L.stand)} · aktualisiert ${datum(L.erstellt.slice(0, 10))}`;
  $("banner").innerHTML = L.demo
    ? `<div class="banner"><strong>Demo-Daten.</strong> Alle Werte sind synthetisch und dienen nur der Vorschau.</div>`
    : `<div class="banner info">Nur öffentliche Daten. Kostenanteile und Brötchenpreise sind Annahmen je Betriebstyp – mit eigenen Preisen im Brötchenrechner anpassen.</div>`;
  $("headline").textContent = lb.headline;
  $("botschaften").innerHTML = lb.kernbotschaften.map((k) => `<li>${fett(k.text)}</li>`).join("");
  const f = L.fristen.filter((x) => x.tage >= -30).slice(0, 4);
  $("fristen-kurz").innerHTML = f.length
    ? `<table class="matrix"><tbody>${f.map((x) => `<tr><td class="num"><strong>${datum(x.datum)}</strong><br><span class="klein">${x.tage >= 0 ? `in ${x.tage} Tagen` : "läuft"}</span></td><td>${esc(x.thema)}</td></tr>`).join("")}</tbody></table>`
    : `<p class="leer">Keine Fristen in den nächsten Monaten.</p>`;
}

function renderTypen() {
  $("typen").innerHTML = S.lage.typen.map((t) => `<button type="button" data-id="${t.id}" aria-pressed="${t.id === S.typ}">${esc(t.name)}</button>`).join("");
  $("typen").onclick = (e) => {
    if (!e.target.dataset.id) return;
    S.typ = e.target.dataset.id;
    [...$("typen").children].forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === S.typ));
    renderTyp();
  };
  const set = (id, key) => {
    $(id).oninput = () => {
      const v = parseFloat($(id).value.replace(",", "."));
      if (v > 0) { S.preise[S.typ][key] = v; renderRechner(); }
    };
  };
  set("in-broetchen", "b");
  set("in-brot", "k");
}

function renderTyp() {
  renderKosten();
  renderRechner();
  renderVerlauf();
  nummerieren();
}

/* ---------- Kosten ---------- */
function renderKosten() {
  const t = typ(), vj = t.preisbedarf_vorjahr;
  const zeilen = S.lage.kostenbloecke.map((b) => ({ ...b, anteil: t.anteile[b.id], beitrag: vj.beitraege[b.id] }))
    .sort((a, b) => b.beitrag - a.beitrag);
  const top = zeilen.find((z) => z.beitrag > 0.05), ent = [...zeilen].reverse().find((z) => z.beitrag < -0.05);
  $("kosten-titel").textContent = (top ? `${top.name} treibt die Kosten am stärksten` : "Kein Kostenblock treibt die Kosten deutlich")
    + (ent ? `, ${ent.name} entlastet` : "");
  $("kosten-unter").textContent = `${t.name} · Veränderung ${mText(vj.basis)} → ${mText(vj.ziel)} · Preisbedarf gesamt ${pct(vj.prozent)}`;
  const max = Math.max(1, ...zeilen.map((z) => Math.abs(z.beitrag)));
  $("kosten").innerHTML = `<thead><tr><th>Kostenblock</th><th class="num">Anteil am Umsatz</th><th class="num">Preis zum Vorjahr</th><th>Signal</th>
    <th>Beitrag zum Preisbedarf</th><th class="num">Pp.</th><th>Quelle</th></tr></thead><tbody>${zeilen.map((z) => {
      const w = (50 * Math.abs(z.beitrag)) / max;
      return `<tr><td><strong>${esc(z.name)}</strong></td><td class="num">${zahl(z.anteil, 1)} %</td>
      <td class="num">${z.verfuegbar ? pct(z.veraenderung_vorjahr) : "fehlt"}</td><td>${ampel(z.ampel)}</td>
      <td><div class="divbar" aria-hidden="true"><div class="mitte"></div><div class="wert ${z.beitrag >= 0 ? "pos" : "neg"}" style="${z.beitrag >= 0 ? `left:50%;width:${w}%` : `left:${50 - w}%;width:${w}%`}"></div></div></td>
      <td class="num">${pp(z.beitrag)}</td><td class="klein">${esc(z.quelle)}${z.typ === "eurostat" || z.typ === "agrifood" ? ` · ${mText(z.stand)}` : ""}</td></tr>`;
    }).join("")}
    <tr><td><strong>Preisbedarf gesamt</strong></td><td class="num">${zahl(100 - Object.values(t.anteile).reduce((a, b) => a + b, 0), 1)} % Marge</td><td></td><td></td><td></td>
    <td class="num"><strong>${pp(vj.prozent)}</strong></td><td class="klein">${vj.fehlend.length ? `ohne Daten: ${vj.fehlend.length} Block` : `Abdeckung ${vj.abdeckung_pct} %`}</td></tr></tbody>`;
}

/* ---------- Brötchenrechner ---------- */
function renderRechner() {
  const t = typ(), vj = t.preisbedarf_vorjahr, aus = t.ausblick, p = S.preise[t.id];
  $("in-broetchen").value = p.b.toFixed(2);
  $("in-brot").value = p.k.toFixed(2);
  const cB = p.b * vj.prozent, cK = p.k * vj.prozent;
  const aB = aus ? p.b * aus.prozent : null;
  const vpi = S.lage.brotpreis.vorjahr_pct;
  $("rechner-titel").textContent = `Eine ${t.name} braucht ${zahl(cB, 1)} Cent mehr je Brötchen als vor einem Jahr`
    + (aus ? ` – ab ${MONATE[+aus.ziel.slice(5, 7) - 1]} weitere ${zahl(aB, 1)} Cent` : "");
  $("rechner-unter").textContent = `${t.name}: ${t.beschreibung} · Preisbedarf, um die Marge zu halten`;
  const luecke = vpi == null ? null : vj.prozent - vpi;
  $("rechner").innerHTML = `
    <div><span class="lbl">Preisbedarf zum Vorjahr</span><span class="wert">${pct(vj.prozent)}</span></div>
    <div><span class="lbl">Je Brötchen</span><span class="wert">+${zahl(cB, 1)} Cent</span></div>
    <div><span class="lbl">Je kg Brot</span><span class="wert">+${zahl(cK, 0)} Cent</span></div>
    <div><span class="lbl">Brot & Backwaren (Verbraucher)</span><span class="wert">${pct(vpi)}</span>${luecke != null ? `<span class="klein">${luecke > 0.3 ? `Lücke ${zahl(luecke, 1)} Pp.` : "Kosten gedeckt"}</span>` : ""}</div>
    <div><span class="lbl">Ab ${aus ? mText(aus.ziel) : "–"} zusätzlich</span><span class="wert">${aus ? `${pct(aus.prozent)} · ${zahl(aB, 1)} Ct` : "–"}</span></div>`;
  $("rechner-fuss").textContent = `Grundlage: Muster-GuV „${t.name}“, Kostenentwicklung ${mText(vj.basis)} bis ${mText(vj.ziel)}. `
    + `Ausblick: Preise eingefroren, nur Mindestlohn (gesetzlich festgelegt) und Tarifannahme fortgeschrieben. `
    + `Brotpreise: ${S.lage.brotpreis.quelle || "Eurostat"}, Deutschland.`;
}

/* ---------- Verlauf / Backtest ---------- */
function chart(id, cfg) {
  if (S.charts[id]) S.charts[id].destroy();
  S.charts[id] = new Chart($(id), cfg);
}

function markierungen(liste) {
  return {
    id: "mark",
    afterDraw(ch) {
      const { ctx, chartArea: a, scales: { x } } = ch;
      ctx.save();
      ctx.font = "11px Helvetica, Arial, sans-serif";
      liste.forEach(([d, txt], i) => {
        if (!d) return;
        const px = x.getPixelForValue(new Date(d + "-01"));
        if (px < a.left || px > a.right) return;
        ctx.strokeStyle = css("--text-primary"); ctx.fillStyle = css("--text-primary");
        ctx.setLineDash([4, 3]); ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
        ctx.fillText(txt, px + 4, a.top + 12 + i * 14);
      });
      const act = ch.tooltip && ch.tooltip.getActiveElements();
      if (act && act.length) {
        ctx.setLineDash([]); ctx.globalAlpha = 0.3; ctx.strokeStyle = css("--text-primary");
        ctx.beginPath(); ctx.moveTo(act[0].element.x, a.top); ctx.lineTo(act[0].element.x, a.bottom); ctx.stroke();
      }
      ctx.restore();
    },
  };
}

function achsen(einheit) {
  const t2 = css("--text-secondary");
  return {
    x: { type: "time", time: { tooltipFormat: "MMMM yyyy" }, grid: { display: false }, border: { color: css("--line-stark") }, ticks: { color: t2, maxTicksLimit: 8, font: { size: 11 } } },
    y: { grid: { color: css("--line") }, border: { display: false }, ticks: { color: t2, font: { size: 11 }, callback: (v) => `${zahl(v)}${einheit}` } },
  };
}

function renderVerlauf() {
  const t = typ(), vl = t.vorlauf, br = S.lage.brotpreis.relativ_basis || {};
  $("verlauf-titel").textContent = vl && vl.vorlauf_monate != null
    ? `Der Kostendruck überschritt +5 % im ${mText(vl.kosten_ab)}, die Brotpreise erst im ${mText(vl.brotpreis_ab)} – ${vl.vorlauf_monate} Monate Vorlauf`
    : "Kostendruck und Brotpreise im Zeitverlauf";
  $("verlauf-fuss").textContent = `Backtest mit den heutigen Regeln (${t.name}). Preisbedarf: Muster-GuV mit Kostenindikatoren; Brotpreise: Verbraucherpreise Deutschland (Eurostat). `
    + `Markiert: erster Monat über +5 % gegenüber Januar 2021.`;
  const ds = [
    { label: `Preisbedarf ${t.name}`, data: t.verlauf.map((p) => ({ x: p.monat + "-01", y: p.preisbedarf })), borderColor: css("--series-1"), backgroundColor: css("--series-1") },
    { label: "Brot & Backwaren (Verbraucherpreise)", data: Object.entries(br).filter(([m]) => m >= (S.lage.backtest.basis || "2021-01")).sort().map(([m, v]) => ({ x: m + "-01", y: v })), borderColor: css("--series-2"), backgroundColor: css("--series-2") },
  ].map((d) => ({ ...d, borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, pointHitRadius: 8, tension: 0.2 }));
  chart("verlauf-chart", {
    type: "line", data: { datasets: ds },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
      scales: achsen(" %"),
      plugins: {
        legend: { position: "top", align: "start", labels: { color: css("--text-primary"), boxWidth: 14, boxHeight: 2, font: { size: 12 } } },
        tooltip: { backgroundColor: css("--line-stark"), titleColor: css("--surface-0"), bodyColor: css("--surface-0"), callbacks: { label: (c) => `${c.dataset.label}: ${pct(c.parsed.y)}` } },
      },
    },
    plugins: [markierungen(vl ? [[vl.kosten_ab, "Kosten > +5 %"], [vl.brotpreis_ab, "Brotpreise > +5 %"]] : [])],
  });
}

/* ---------- Frühindikatoren ---------- */
function renderFrueh() {
  const f = S.lage.fruehindikatoren || {};
  const alt = (m) => (+S.lage.stand.slice(0, 4) * 12 + +S.lage.stand.slice(5, 7)) - (+m.slice(0, 4) * 12 + +m.slice(5, 7)) > 6;
  const ids = ["weizen", "roggen", "butter", "eier", "zucker"].filter((k) => f[k] && !alt(f[k].letzter_monat));
  if (!ids.length) { $("frueh-titel").textContent = "Frühindikatoren derzeit nicht verfügbar"; return; }
  const staerkster = ids.reduce((a, b) => (Math.abs(f[b].veraenderung_3m ?? 0) > Math.abs(f[a].veraenderung_3m ?? 0) ? b : a));
  const s = f[staerkster];
  $("frueh-titel").textContent = `${s.name} bewegt sich am stärksten: ${pct(s.veraenderung_3m)} in drei Monaten`;
  $("frueh").innerHTML = ids.map((k) => `<div class="mini"><h4>${esc(f[k].name)}</h4>
    <div><span class="zahl">${zahl(f[k].wert, 0)}</span> <span class="klein">${esc(f[k].einheit)} · ${mText(f[k].letzter_monat)}</span></div>
    <div class="klein">3 Monate ${pct(f[k].veraenderung_3m)} · 12 Monate ${pct(f[k].veraenderung_12m)}</div>
    <div class="box"><canvas id="mini-${k}" role="img" aria-label="Preisverlauf ${esc(f[k].name)}"></canvas></div></div>`).join("");
  const grenze = new Date(Date.now() - 3 * 365 * 864e5);
  ids.forEach((k) => {
    const pts = (f[k].woche && f[k].woche.length ? f[k].woche.map(([d, v]) => ({ x: d, y: v }))
      : Object.entries(f[k].monat).map(([m, v]) => ({ x: m + "-01", y: v }))).filter((p) => new Date(p.x) >= grenze);
    chart(`mini-${k}`, {
      type: "line",
      data: { datasets: [{ label: f[k].name, data: pts, borderColor: css("--series-1"), borderWidth: 1.5, pointRadius: 0, pointHitRadius: 6, tension: 0.2 }] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
        scales: { x: { type: "time", display: false }, y: { display: true, grid: { color: css("--line") }, border: { display: false }, ticks: { color: css("--text-secondary"), font: { size: 10 }, maxTicksLimit: 3, callback: (v) => zahl(v) } } },
        plugins: { legend: { display: false }, tooltip: { backgroundColor: css("--line-stark"), callbacks: { title: (c) => datum(c[0].raw.x.slice(0, 10)), label: (c) => `${zahl(c.parsed.y, 1)} ${f[k].einheit}` } } },
      },
    });
  });
}

/* ---------- Fristen & Gesetze ---------- */
function renderFristen() {
  const F = S.lage.fristen, next = F.find((x) => x.tage >= 0);
  $("fristen-titel").textContent = F.length
    ? `${F.length} Fristen bis ${F[F.length - 1].datum.slice(0, 4)}${next ? ` – die nächste in ${next.tage} Tagen` : ""}`
    : "Keine Fristen im Betrachtungszeitraum";
  $("fristen").innerHTML = `<table class="matrix"><thead><tr><th>Datum</th><th>Thema und Bedeutung</th></tr></thead><tbody>${F.map((x) => `<tr>
    <td class="num"><strong>${datum(x.datum)}</strong><br>${x.tage < 0 ? '<span class="tag">läuft</span>' : x.tage <= 45 ? `<span class="tag bald">in ${x.tage} T.</span>` : `<span class="klein">in ${x.tage} Tagen</span>`}</td>
    <td><strong>${esc(x.thema)}</strong><br><span class="klein">${esc(x.betrifft)}</span><br>${esc(x.bedeutung)}
    <br><a class="klein" href="${esc(x.quelle.url)}" target="_blank" rel="noopener">${esc(x.quelle.name)}</a></td></tr>`).join("")}</tbody></table>`;
  const G = S.lage.gesetzesradar || [];
  $("radar-gesetz-titel").textContent = G.length ? `${G.length} aktuelle Verkündung${G.length > 1 ? "en" : ""} mit möglichem Bäckerei-Bezug` : "Keine aktuelle Verkündung mit Bäckerei-Bezug";
  $("gesetze").innerHTML = G.length ? G.slice(0, 10).map((g) => `<li><a href="${esc(g.link)}" target="_blank" rel="noopener">${esc(g.titel)}</a><br>
    <span class="klein">${esc(g.datum.slice(0, 16))} · ${g.stichwoerter.map((s) => `<span class="tag">${esc(s)}</span>`).join("")}</span></li>`).join("")
    : `<li class="klein">Der Filter prüft die letzten Einträge des Bundesgesetzblatts auf ${"Stichwörter wie Mindestlohn, Lebensmittel, Verpackung, Rechnung"}.</li>`;
}

/* ---------- Standorte ---------- */
function renderStandorte() {
  const R = S.lage.radar;
  if (!R || !R.zaehlung) {
    $("standort-titel").textContent = R && R.hinweis ? R.hinweis : "Standortdaten derzeit nicht verfügbar";
    return;
  }
  const k0 = R.ketten[0];
  $("standort-titel").textContent = `${zahl(R.summe)} Bäckereien in Norddeutschland erfasst`
    + (k0 ? ` – ${k0.name} mit ${zahl(k0.filialen)} Einträgen größter Filialist` : "")
    + (R.vergleich_mit ? `; ${R.neu_anzahl} neu, ${R.weg_anzahl} entfernt seit ${datum(R.vergleich_mit)}` : "");
  if (R.hinweis) $("veraenderungen").dataset.hinweis = R.hinweis;
  $("laender").innerHTML = `<thead><tr><th>Land</th><th class="num">Bäckereien</th><th class="num">Discounter</th><th class="num">Discounter je 10 Bäckereien</th></tr></thead><tbody>${R.zaehlung.map((z) => `<tr>
    <td><strong>${esc(z.land)}</strong></td><td class="num">${zahl(z.baeckereien)}</td><td class="num">${zahl(z.discounter)}</td><td class="num">${zahl(z.baeckereien ? (10 * z.discounter) / z.baeckereien : null, 1)}</td></tr>`).join("")}</tbody>`;
  $("ketten").innerHTML = `<thead><tr><th>Name laut OSM</th><th class="num">Einträge</th></tr></thead><tbody>${R.ketten.slice(0, 8).map((k) => `<tr><td>${esc(k.name)}</td><td class="num">${zahl(k.filialen)}</td></tr>`).join("")}</tbody>`;
  const liste = (xs) => xs.slice(0, 15).map((r) => `<li>${esc(r.n || "Bäckerei")} <span class="klein">${esc([r.p, r.o].filter(Boolean).join(" ") || r.land)}</span></li>`).join("");
  $("veraenderungen").innerHTML = R.vergleich_mit
    ? `<div class="zwei" style="margin-top:20px"><div><h3 class="block-titel">Neu seit ${datum(R.vergleich_mit)} (${R.neu_anzahl})</h3><ul class="liste-klein">${liste(R.neu) || '<li class="klein">keine</li>'}</ul></div>
       <div><h3 class="block-titel">Entfernt seit ${datum(R.vergleich_mit)} (${R.weg_anzahl})</h3><ul class="liste-klein">${liste(R.weg) || '<li class="klein">keine</li>'}</ul></div></div>`
    : `<p class="leer" style="margin-top:14px">${R.hinweis ? esc(R.hinweis) + ". " : ""}Neue und geschlossene Standorte erscheinen ab dem nächsten monatlichen Abgleich.</p>`;
  const dunkel = matchMedia("(prefers-color-scheme: dark)").matches;
  S.karte = L.map("karte", { scrollWheelZoom: false, preferCanvas: true }).setView([53.4, 9.8], 7);
  L.tileLayer(`https://{s}.basemaps.cartocdn.com/${dunkel ? "dark_all" : "light_all"}/{z}/{x}/{y}{r}.png`, {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>', subdomains: "abcd", maxZoom: 16,
  }).addTo(S.karte);
  const r = L.canvas({ padding: 0.3 });
  R.punkte.forEach(([la, lo, n, land, kette]) => {
    L.circleMarker([la, lo], { renderer: r, radius: kette ? 3.2 : 2.6, weight: 0, fillOpacity: kette ? 0.9 : 0.55,
      fillColor: kette ? css("--series-1") : css("--s0") }).bindTooltip(`${esc(n)} · ${esc(land)}`).addTo(S.karte);
  });
  setTimeout(() => S.karte.invalidateSize(), 60);
}

/* ---------- Insolvenzen ---------- */
function renderInsolvenzen() {
  const I = S.lage.insolvenzen;
  if (!I) { $("insolvenz-titel").textContent = "Insolvenzradar folgt mit dem nächsten Lauf"; return; }
  const laender = Object.entries(I.je_land_365 || {}).sort((a, b) => b[1] - a[1]);
  $("insolvenz-titel").textContent = I.nord_365
    ? `${I.nord_365} ${I.nord_365 > 1 ? "Insolvenzfälle" : "Insolvenzfall"} bei Bäckereien in Norddeutschland in 12 Monaten`
      + (laender.length > 1 ? ` – die meisten in ${laender[0][0]}` : laender.length ? ` – in ${laender[0][0]}` : "")
      + `; ${I.nord_90} davon neu in den letzten 90 Tagen`
    : `Kein gemeldeter Insolvenzfall in Norddeutschland in 12 Monaten – bundesweit ${I.bund_90} Meldungen in 90 Tagen`;
  const zeile = (f) => `<tr><td class="num">${datum(f.letzte)}${f.erste !== f.letzte ? `<br><span class="klein">seit ${datum(f.erste)}</span>` : ""}</td>
    <td><strong>${esc(f.name || (f.ort ? `Bäckerei in ${f.ort}` : "Bäckerei (ohne Namen)"))}</strong><br>
    <a class="klein" href="${esc(f.link)}" target="_blank" rel="noopener">${esc(f.titel)}</a></td>
    <td>${esc(f.region || "")}<br><span class="klein">${f.berichte} Bericht${f.berichte > 1 ? "e" : ""} · ${esc(f.quelle)}</span></td></tr>`;
  $("insolvenz-nord").innerHTML = I.nord.length
    ? `<thead><tr><th>Letzter Bericht</th><th>Betrieb · neueste Schlagzeile</th><th>Land · Berichte</th></tr></thead><tbody>${I.nord.slice(0, 12).map(zeile).join("")}</tbody>`
    : `<tbody><tr><td class="leer">Keine Meldungen mit norddeutschem Ortsbezug.</td></tr></tbody>`;
  $("insolvenz-bund").innerHTML = I.bundesweit.length
    ? I.bundesweit.slice(0, 10).map((f) => `<li>${datum(f.letzte)} · <a href="${esc(f.link)}" target="_blank" rel="noopener">${esc(f.titel)}</a> <span class="klein">${esc(f.quelle)}</span></li>`).join("")
    : `<li class="klein">Keine weiteren Meldungen.</li>`;
}

/* ---------- Anhang ---------- */
function renderAnhang() {
  const T = S.lage.typen, B = S.lage.kostenbloecke;
  $("guv").innerHTML = `<thead><tr><th>Kostenblock</th>${T.map((t) => `<th class="num">${esc(t.name)}</th>`).join("")}</tr></thead><tbody>
    ${B.map((b) => `<tr><td>${esc(b.name)}</td>${T.map((t) => `<td class="num">${zahl(t.anteile[b.id], 1)} %</td>`).join("")}</tr>`).join("")}
    <tr><td><strong>Marge</strong></td>${T.map((t) => `<td class="num"><strong>${zahl(100 - Object.values(t.anteile).reduce((a, b) => a + b, 0), 1)} %</strong></td>`).join("")}</tr>
    <tr><td>Brötchenpreis (Annahme)</td>${T.map((t) => `<td class="num">${zahl(t.broetchen_preis_eur, 2)} €</td>`).join("")}</tr></tbody>`;
  $("quellen").innerHTML = S.lage.quellen_status.map((q) => `<li><span aria-label="${q.ok ? "verfügbar" : "Fehler"}">${q.ok ? "✓" : "✕"}</span><span>${esc(q.name)}</span><span class="klein">${esc(q.hinweis.length > 140 ? q.hinweis.slice(0, 137) + "…" : q.hinweis)}</span></li>`).join("");
}

function nummerieren() {
  let n = 0;
  document.querySelectorAll(".exhibit").forEach((ex) => { ex.querySelector(".nr").textContent = `Abbildung ${++n}`; });
}

start();
