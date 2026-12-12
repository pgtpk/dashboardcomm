/* Agrar-Frühwarnsystem – Dashboard im Beratungsstil (statisch, liest data/*.json) */
"use strict";

const STUFE = [
  { label: "Unauffällig", ico: "–" },
  { label: "Beobachten", ico: "!" },
  { label: "Warnung", ico: "▲" },
  { label: "Kritisch", ico: "‼" },
];
const SERIE_VAR = { arabica: "--series-1", robusta: "--series-2", olivenoel: "--series-1" };
const GDACS_TYP = { DR: "Dürre", TC: "Tropischer Wirbelsturm", FL: "Überschwemmung", WF: "Waldbrand", VO: "Vulkan", EQ: "Erdbeben" };
const MARKT = { offen: "Noch nicht eingepreist", teilweise: "Teilweise eingepreist", weitgehend: "Weitgehend eingepreist", unbekannt: "Nicht messbar" };
const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const ZEITRAUM = [["1J", 365], ["2J", 730], ["5J", 1826], ["Max", 99999]];

const S = { lage: null, preise: {}, log: [], backtest: null, auswahl: null, zeitraum: "2J", karte: null, layer: null, chart: null };
const root = document.querySelector(".viz-root");
const css = (v) => getComputedStyle(root).getPropertyValue(v).trim();
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fett = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
const zahl = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : Number(v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v) => (v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${zahl(Math.abs(v), 1)} %`);
const datum = (iso) => (iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("de-DE") : "–");
const monatJahr = (iso) => { const d = new Date(iso + "T00:00:00"); return `${MONATE[d.getMonth()]} ${d.getFullYear()}`; };
const status = (s) => `<span class="status st${s}"><span class="ico" aria-hidden="true">${STUFE[s].ico}</span>${STUFE[s].label}</span>`;
const rohstoff = () => S.lage.rohstoffe.find((r) => r.id === S.auswahl);
const titel = (id) => S.lage.lagebild.rohstoffe[id];

function harvey(k) {
  const anteil = { niedrig: 0.25, mittel: 0.5, hoch: 1 }[k] ?? 0;
  const r = 7, c = 8;
  const fuell = anteil >= 1
    ? `<circle cx="${c}" cy="${c}" r="${r}" fill="currentColor"/>`
    : (() => { const a = anteil * 2 * Math.PI, x = c + r * Math.sin(a), y = c - r * Math.cos(a);
        return `<path d="M${c},${c} L${c},${c - r} A${r},${r} 0 ${anteil > 0.5 ? 1 : 0} 1 ${x.toFixed(2)},${y.toFixed(2)} Z" fill="currentColor"/>`; })();
  return `<span class="harvey" style="color:var(--text-primary)"><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
    <circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="currentColor" stroke-width="1.3"/>${fuell}</svg>${esc(k || "–")}</span>`;
}

async function json(pfad, optional = false) {
  try {
    const r = await fetch(`${pfad}?t=${Date.now()}`);
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    if (optional) return null;
    throw e;
  }
}

async function start() {
  try {
    S.lage = await json("data/lage.json");
  } catch (e) {
    $("headline").textContent = "Noch keine Daten – bitte den Workflow „Täglicher Lauf“ starten.";
    return;
  }
  S.preise = (await json("data/preise.json", true)) || {};
  S.log = (await json("data/hypothesen_log.json", true)) || [];
  S.backtest = await json("data/backtest.json", true);
  S.auswahl = [...S.lage.rohstoffe].sort((a, b) => b.ampel - a.ampel || b.angebotsrisiko - a.angebotsrisiko)[0].id;
  renderSummary();
  renderUebersicht();
  renderLernschleife();
  renderAnhang();
  renderDetail();
}

/* ---------------- Lagebild ---------------- */
function renderSummary() {
  const L = S.lage, lb = L.lagebild;
  $("stand").textContent = `Stichtag ${datum(L.stichtag)} · Datenstand ${new Date(L.erstellt).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })} UTC`;
  let b = "";
  if (L.demo) b += `<div class="banner"><strong>Demo-Daten.</strong> Wetter, Preise und Ereignisse sind synthetisch erzeugt. Echte Daten erscheinen nach dem ersten Lauf des Workflows „Täglicher Lauf“.</div>`;
  if (L.beispiel_beschaffung) b += `<div class="banner info">Kontrakte, Mengen und Lieferanten sind <strong>fiktive Beispieldaten</strong>. Im öffentlichen Betrieb werden nie echte Beschaffungsdaten veröffentlicht.</div>`;
  $("banner").innerHTML = b;
  $("headline").textContent = lb.headline;
  $("botschaften").innerHTML = lb.kernbotschaften.map((k) => `<li>${fett(k.text)}</li>`).join("");
  $("handlung").innerHTML = lb.handlungsbedarf.length
    ? `<table class="matrix"><thead><tr><th>Frist</th><th>Kontrakt${L.beispiel_beschaffung ? '<span class="badge">Beispiel</span>' : ""}</th></tr></thead><tbody>${lb.handlungsbedarf
        .map((h) => `<tr><td class="num"><strong>${datum(h.frist)}</strong></td><td>${esc(h.text)}<br><span class="klein">${esc(h.rohstoff)} · ${esc(h.lieferant)} · ${zahl(h.menge_t)} t/Jahr</span></td></tr>`)
        .join("")}</tbody></table>`
    : `<p class="leer">Keine Preisbindung läuft in einem aktiven Wirkfenster aus.</p>`;
}

function renderUebersicht() {
  const L = S.lage;
  $("uebersicht-titel").textContent = L.lagebild.uebersicht_titel;
  $("uebersicht-fussnote").innerHTML = `Angebotsrisiko: Anteil der Weltproduktion in Regionen mit Signal, gewichtet nach Stufe (0,2 / 0,6 / 1,0).
    Konfidenz: ${harvey("niedrig")} · ${harvey("mittel")} · ${harvey("hoch")}`;
  const max = Math.max(30, ...L.rohstoffe.map((r) => r.angebotsrisiko));
  const zeilen = [...L.rohstoffe].sort((a, b) => b.ampel - a.ampel || b.angebotsrisiko - a.angebotsrisiko).map((r) => {
    const h = r.hypothese;
    const ref = r.markt.reihen.find((x) => x.id === r.markt.referenz);
    const kz = ref && ref.kennzahlen;
    const treiber = h ? h.signale.find((s) => s.regel === h.haupt_regel).regel_name : "–";
    return `<tr class="waehlbar ${r.id === S.auswahl ? "aktiv" : ""}" data-id="${r.id}" tabindex="0">
      <td><span class="rohstoff">${esc(r.name)}</span><br><span class="klein">${esc(r.untertitel)}</span></td>
      <td>${status(r.ampel)}</td>
      <td><div class="balken"><span class="num" style="min-width:34px">${zahl(r.angebotsrisiko, 1)}</span><div class="spur"><div class="fuell" style="width:${(100 * r.angebotsrisiko) / max}%"></div></div></div></td>
      <td>${esc(treiber)}</td>
      <td>${h ? esc(MARKT[h.eingepreist.status]) : "–"}<br><span class="klein">${kz ? `${pct(kz.veraenderung_mittel)} in 3 Monaten` : ""}</span></td>
      <td>${h ? esc(h.zeitfenster.ek_text) : "–"}</td>
      <td>${h ? harvey(h.konfidenz) : "–"}</td>
      <td class="num">${h ? `${zahl(h.exposure.menge_im_wirkfenster_t)} t<br><span class="klein">${h.exposure.anteil_pct} % des Volumens</span>` : "–"}</td>
    </tr>`;
  });
  $("uebersicht").innerHTML = `<thead><tr><th>Rohstoff</th><th>Signal</th><th>Angebotsrisiko</th><th>Haupttreiber</th><th>Marktreaktion</th>
    <th>Wirkung Einkaufspreis</th><th>Konfidenz</th><th class="num">Exposure${L.beispiel_beschaffung ? '<span class="badge">Beispiel</span>' : ""}</th></tr></thead><tbody>${zeilen.join("")}</tbody>`;
  const waehle = (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (!tr || (e.type === "keydown" && e.key !== "Enter")) return;
    S.auswahl = tr.dataset.id;
    renderUebersicht();
    renderDetail();
    document.querySelector(".detail-kopf").scrollIntoView({ behavior: "smooth" });
  };
  $("uebersicht").onclick = waehle;
  $("uebersicht").onkeydown = waehle;
}

/* ---------------- Detailanalyse ---------------- */
function renderDetail() {
  const r = rohstoff();
  $("detail-titel").textContent = `Detailanalyse ${r.name}`;
  $("umschalter").innerHTML = S.lage.rohstoffe.map((x) => `<button type="button" data-id="${x.id}" aria-pressed="${x.id === S.auswahl}">${esc(x.name)}</button>`).join("");
  $("umschalter").onclick = (e) => {
    if (!e.target.dataset.id) return;
    S.auswahl = e.target.dataset.id;
    renderUebersicht();
    renderDetail();
  };
  renderHypothese();
  renderKarte();
  renderPreis();
  renderRegionen();
  renderKalender();
  renderExposure();
  nummerieren();
}

function renderHypothese() {
  const r = rohstoff(), h = r.hypothese;
  if (!h) {
    $("hyp-titel").textContent = `${r.name}: kein wetterbedingter Handlungsbedarf`;
    $("hyp-unter").textContent = `Regelbasierte Bewertung zum ${datum(S.lage.stichtag)}`;
    const regeln = r.aktive_regeln.map((x) => esc(x.name)).join(", ");
    $("hypothese").innerHTML = `<p class="leer">Keine Prüfregel überschreitet eine Warnschwelle. Aktive Prüfungen in diesem Monat: ${regeln || "keine – derzeit keine verwundbare Phase"}.</p>`;
    return;
  }
  const treiber = h.signale.find((s) => s.regel === h.haupt_regel).regel_name;
  $("hyp-titel").textContent = `${treiber} setzt die Einkaufspreise für ${r.name} ab ${monatJahr(h.zeitfenster.ek_von)} unter Aufwärtsdruck`;
  $("hyp-unter").textContent = `Kausalkette vom Ereignis bis zum Einkaufspreis · regelbasierte Hypothese vom ${datum(S.lage.stichtag)}`;
  $("hypothese").innerHTML = `
    <div class="chevrons" aria-hidden="true">${h.kausalkette.map((k) => `<div class="chevron">${esc(k.schritt)}</div>`).join("")}</div>
    <div class="ketten-text">${h.kausalkette.map((k) => `<p>${esc(k.text)}</p>`).join("")}</div>
    <div class="kennzahlen">
      <div><span class="lbl">Richtung</span><span class="wert">▲ Steigend</span></div>
      <div><span class="lbl">Größenordnung¹</span><span class="wert">${esc(h.ausmass)}</span></div>
      <div><span class="lbl">Wirkung Einkaufspreis</span><span class="wert">${esc(h.zeitfenster.ek_text)}</span></div>
      <div><span class="lbl">Marktreaktion</span><span class="wert">${esc(MARKT[h.eingepreist.status])}</span></div>
      <div><span class="lbl">Konfidenz</span><span class="wert">${harvey(h.konfidenz)}</span></div>
    </div>
    <div class="massnahmen-raster">
      <div><h3 class="block-titel">Empfohlene Maßnahmen</h3><ol class="liste">${h.massnahmen.map((m) => `<li>${esc(m)}</li>`).join("")}</ol></div>
      <div><h3 class="block-titel">Was dagegen spricht</h3><ul class="liste">${h.gegenindikatoren.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>
    </div>
    <p class="fussnote">1) ${esc(h.ausmass_hinweis)} Konfidenz: ${esc(h.konfidenz_gruende.join("; "))}.
      Weiterführend: ${h.quellen.map((q) => `<a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.name)}</a>`).join(" · ")}</p>`;
}

function renderKarte() {
  const r = rohstoff();
  $("karte-titel").textContent = titel(r.id).karte;
  const dunkel = matchMedia("(prefers-color-scheme: dark)").matches;
  if (!S.karte) {
    S.karte = L.map("karte", { worldCopyJump: true, scrollWheelZoom: false }).setView([15, 0], 2);
    L.tileLayer(`https://{s}.basemaps.cartocdn.com/${dunkel ? "dark_all" : "light_all"}/{z}/{x}/{y}{r}.png`, {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
      subdomains: "abcd", maxZoom: 10,
    }).addTo(S.karte);
  }
  if (S.layer) S.layer.remove();
  S.layer = L.layerGroup().addTo(S.karte);
  const pts = [];
  [...r.regionen].sort((a, b) => b.gewicht - a.gewicht).forEach((g) => {
    const mess = (g.messungen || []).map((m) => `<li>${esc(m.name)}: <b>${m.wert == null ? "–" : zahl(m.wert, m.einheit === "°C" ? 1 : 0) + " " + esc(m.einheit)}</b></li>`).join("");
    L.circleMarker([g.lat, g.lon], {
      radius: 4 + Math.sqrt(g.gewicht) * 2.6, color: css("--surface-0"), weight: 2,
      fillColor: css(`--s${g.stufe}`), fillOpacity: 0.95,
    }).bindPopup(`<b>${esc(g.name)}</b>${g.sorte ? ` · ${esc(g.sorte)}` : ""}<br>Anteil Weltproduktion ≈ ${g.gewicht} %<br>${status(g.stufe)}
      ${mess ? `<ul style="padding-left:16px;margin:6px 0 0">${mess}</ul>` : "<br><i>Derzeit keine verwundbare Phase.</i>"}`).addTo(S.layer);
    pts.push([g.lat, g.lon]);
  });
  (r.meldungen || []).forEach((m) => {
    L.marker([m.lat, m.lon], {
      icon: L.divIcon({ className: "", html: `<div style="width:12px;height:12px;transform:rotate(45deg);background:${css("--text-primary")};border:2px solid ${css("--surface-0")}"></div>`, iconSize: [12, 12] }),
    }).bindPopup(`<b>${esc(GDACS_TYP[m.typ] || m.typ)}</b> · Stufe ${esc(m.stufe)}<br>${esc(m.titel)}<br>${m.entfernung_km} km von ${esc(m.naechste_region)}<br><a href="${esc(m.link)}" target="_blank" rel="noopener">GDACS</a>`).addTo(S.layer);
  });
  S.karte.fitBounds(pts, { padding: [24, 24], maxZoom: 4 });
  setTimeout(() => S.karte.invalidateSize(), 50);
  $("legende").innerHTML = STUFE.map((_, i) => status(i)).join("") + `<span>◆ Katastrophenmeldung (GDACS)</span>`;
}

function renderPreis() {
  const r = rohstoff();
  $("preis-titel").textContent = titel(r.id).preis;
  const tage = ZEITRAUM.find((z) => z[0] === S.zeitraum)[1];
  const reihen = S.preise[r.id] || {};
  const datasets = [];
  let einheit = "";
  Object.entries(reihen).forEach(([id, rr]) => {
    const daten = rr.tag && tage <= 730 ? rr.tag : rr.monat;
    if (!daten) return;
    einheit = rr.einheit;
    const ende = new Date(daten[daten.length - 1][0]);
    const grenze = new Date(ende.getTime() - tage * 864e5);
    datasets.push({
      label: rr.name, data: daten.filter(([d]) => new Date(d) >= grenze).map(([d, v]) => ({ x: d, y: v })),
      borderColor: css(SERIE_VAR[id] || "--series-1"), backgroundColor: css(SERIE_VAR[id] || "--series-1"),
      borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, pointHitRadius: 8, tension: 0.2,
    });
  });
  const tagesdaten = Object.values(reihen).some((rr) => rr.tag);
  $("preis-unter").textContent = `${r.name}, Weltmarktpreis in ${einheit} · ${tagesdaten ? "Tagesschluss" : "Monatsmittel"}`;
  const q = [...new Set(r.markt.reihen.map((x) => x.quelle).filter(Boolean))];
  $("preis-quelle").textContent = `Quelle: ${q.join("; ") || "–"}.${r.markt.hinweis ? " " + r.markt.hinweis : ""} Gestrichelt: Erstellung einer Hypothese.`;
  $("zeitraum").innerHTML = ZEITRAUM.map(([k]) => `<button type="button" data-z="${k}" aria-pressed="${k === S.zeitraum}">${k}</button>`).join("");
  $("zeitraum").onclick = (e) => { if (e.target.dataset.z) { S.zeitraum = e.target.dataset.z; renderPreis(); } };
  const markierungen = S.log.filter((e) => e.rohstoff === r.id).map((e) => e.erstellt);
  if (S.chart) S.chart.destroy();
  const t2 = css("--text-secondary");
  S.chart = new Chart($("preis-chart"), {
    type: "line",
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      layout: { padding: { right: 8 } },
      scales: {
        x: { type: "time", time: { tooltipFormat: "MMMM yyyy" }, grid: { display: false }, border: { color: css("--line-stark") },
             ticks: { color: t2, maxTicksLimit: 7, font: { size: 11 } } },
        y: { grid: { color: css("--line") }, border: { display: false }, ticks: { color: t2, font: { size: 11 }, callback: (v) => zahl(v) } },
      },
      plugins: {
        legend: { display: datasets.length > 1, position: "top", align: "start",
                  labels: { color: css("--text-primary"), boxWidth: 14, boxHeight: 2, font: { size: 12 } } },
        tooltip: { backgroundColor: css("--line-stark"), titleColor: css("--surface-0"), bodyColor: css("--surface-0"),
                   callbacks: { label: (c) => `${c.dataset.label}: ${zahl(c.parsed.y, 1)} ${einheit}` } },
      },
    },
    plugins: [{
      id: "markierungen",
      afterDraw(ch) {
        const { ctx, chartArea: a, scales: { x } } = ch;
        ctx.save();
        ctx.strokeStyle = css("--text-primary");
        markierungen.forEach((d) => {
          const px = x.getPixelForValue(new Date(d));
          if (px < a.left || px > a.right) return;
          ctx.setLineDash([4, 3]); ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
        });
        const act = ch.tooltip && ch.tooltip.getActiveElements();
        if (act && act.length) {
          ctx.setLineDash([]); ctx.globalAlpha = 0.3;
          ctx.beginPath(); ctx.moveTo(act[0].element.x, a.top); ctx.lineTo(act[0].element.x, a.bottom); ctx.stroke();
        }
        ctx.restore();
      },
    }],
  });
}

function renderRegionen() {
  const r = rohstoff();
  $("regionen-titel").textContent = titel(r.id).regionen;
  $("regionen-unter").textContent = `${r.name} · Messwerte je Anbauregion · Weitergabe in Einkaufspreise ${r.weitergabe.ek_monate[0]}–${r.weitergabe.ek_monate[1]} Monate · Marktpuffer: ${r.puffer.stufe}`;
  const max = Math.max(...r.regionen.map((g) => g.gewicht));
  const zeilen = [...r.regionen].sort((a, b) => b.stufe - a.stufe || b.gewicht - a.gewicht).map((g) => `<tr>
    <td><strong>${esc(g.name)}</strong>${g.sorte ? `<br><span class="klein">${esc(g.sorte)}</span>` : ""}</td>
    <td><div class="balken"><span class="num" style="min-width:34px">${g.gewicht} %</span><div class="spur"><div class="fuell" style="width:${(100 * g.gewicht) / max}%"></div></div></div></td>
    <td>${status(g.stufe)}</td>
    <td>${(g.messungen || []).map((m) => `${esc(m.name)}: <strong>${m.wert == null ? "–" : zahl(m.wert, m.einheit === "°C" ? 1 : 0) + " " + esc(m.einheit)}</strong>${m.hinweis ? ` <span class="klein">(${esc(m.hinweis)})</span>` : ""}`).join("<br>") || '<span class="klein">keine verwundbare Phase</span>'}</td>
  </tr>`).join("");
  $("regionen").innerHTML = `<thead><tr><th>Region</th><th>Anteil Weltproduktion</th><th>Signal</th><th>Messwerte</th></tr></thead><tbody>${zeilen}</tbody>`;
}

function renderKalender() {
  const r = rohstoff();
  $("kalender-titel").textContent = titel(r.id).kalender;
  const jetzt = new Date(S.lage.stichtag + "T00:00:00").getMonth() + 1;
  const k = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
  $("kalender").innerHTML = r.kalender.map((g) => `<div class="kal-gruppe"><div class="titel">${esc(g.region_gruppe)}</div>
    <div class="kal"><span></span>${k.map((m, i) => `<span class="m ${i + 1 === jetzt ? "jetzt" : ""}">${m}</span>`).join("")}
    ${g.phasen.map((p) => `<span class="phase" title="${esc(p.risiko)}">${esc(p.phase)}</span>${k.map((_, i) =>
      `<span class="zelle ${p.monate.includes(i + 1) ? "an" : ""} ${i + 1 === jetzt ? "jetzt" : ""}" title="${esc(p.phase)}: ${esc(p.risiko)}"></span>`).join("")}`).join("")}
    </div></div>`).join("");
}

function renderExposure() {
  const r = rohstoff(), h = r.hypothese;
  $("ex-exposure").hidden = !h;
  if (!h) return;
  const e = h.exposure;
  $("exposure-titel").textContent = titel(r.id).exposure;
  $("exposure-unter").innerHTML = `Kontrakte mit Preisbindungsende bis ${datum(e.wirkfenster_bis)}${e.beispieldaten ? '<span class="badge">fiktive Beispieldaten</span>' : ""}`;
  $("exposure").innerHTML = e.kontrakte.length
    ? `<table class="matrix"><thead><tr><th>Kontrakt</th><th class="num">t / Jahr</th><th class="num">Preisbindung bis</th></tr></thead><tbody>${e.kontrakte
        .map((k) => `<tr><td><strong>${esc(k.id)}</strong> ${esc(k.artikel)}<br><span class="klein">${esc(k.lieferant)} · ${esc(k.absicherung || "")}</span></td>
          <td class="num">${zahl(k.menge_t_jahr)}</td><td class="num">${datum(k.preis_fix_bis)}<br><span class="klein">${k.abgelaufen ? "abgelaufen" : k.monate_bis_ende === 0 ? "diesen Monat" : k.monate_bis_ende === 1 ? "in 1 Monat" : `in ${k.monate_bis_ende} Monaten`}</span></td></tr>`)
        .join("")}</tbody></table><p class="fussnote">Gesamtvolumen ${esc(r.name)}: ${zahl(e.menge_gesamt_t)} t/Jahr. Quelle: ${e.beispieldaten ? "fiktive Beispieldaten" : "Einkaufssystem"}</p>`
    : `<p class="leer">Kein Kontrakt verliert im Wirkfenster seine Preisbindung.</p>`;
}

/* ---------------- Lernschleife ---------------- */
function renderLernschleife() {
  const log = [...S.log].reverse();
  const aus = log.filter((e) => ["bestätigt", "widerlegt", "neutral"].includes(e.status));
  const best = aus.filter((e) => e.status === "bestätigt").length;
  $("bilanz-titel").textContent = aus.length
    ? `${best} von ${aus.length} ausgewerteten Hypothesen bestätigt – Trefferquote ${Math.round((100 * best) / aus.length)} %`
    : log.length ? `${log.length} Hypothese${log.length > 1 ? "n" : ""} in Beobachtung – erste Auswertung nach 90 Tagen`
    : "Noch keine Hypothesen – die Bilanz startet mit dem ersten Signal";
  const name = (id) => (S.lage.rohstoffe.find((r) => r.id === id) || { name: id }).name;
  $("bilanz").innerHTML = log.length
    ? `<table class="matrix"><thead><tr><th>Erstellt</th><th>Hypothese</th><th class="num">+30 T</th><th class="num">+90 T</th><th class="num">+180 T</th><th>Status</th></tr></thead><tbody>
      ${log.slice(0, 12).map((e) => `<tr><td class="num">${datum(e.erstellt)}</td><td><strong>${esc(name(e.rohstoff))}</strong> · ${esc(e.titel.split("–").slice(-1)[0].trim())}<br>
        <span class="klein">${e.tage_aktiv} ${e.tage_aktiv === 1 ? "Tag" : "Tage"} aktiv · max. ${STUFE[e.stufe_max].label}</span></td>
        <td class="num">${pct(e.auswertung["30"])}</td><td class="num">${pct(e.auswertung["90"])}</td><td class="num">${pct(e.auswertung["180"])}</td><td>${esc(e.status)}</td></tr>`).join("")}
      </tbody></table><p class="fussnote">Bestätigt: Weltmarktpreis nach 90 Tagen mindestens +3 %; widerlegt: mindestens −3 %. Referenz: IMF-Monatsmittel.</p>`
    : `<p class="leer">Jede Hypothese wird mit Referenzpreis protokolliert und nach 30, 90 und 180 Tagen ausgewertet.</p>`;

  const bt = S.backtest;
  if (!bt || !bt.faelle) {
    $("backtest-titel").textContent = "Backtest folgt mit dem ersten echten Lauf";
    $("backtest").innerHTML = `<p class="leer">Geprüft werden Frost in Brasilien 2021, Dürre in Brasilien 2014, Hitze und Dürre in Spanien 2022 und 2023 sowie ein Kontrollfall ohne Ereignis.</p>`;
    return;
  }
  const ereignisse = bt.faelle.filter((f) => !f.id.includes("kontrolle"));
  const gewarnt = ereignisse.filter((f) => f.ampel >= 2);
  const sechs = gewarnt.map((f) => f.preis.veraenderung && f.preis.veraenderung["6"]).filter((v) => v != null);
  const mittel = sechs.length ? sechs.reduce((a, b) => a + b, 0) / sechs.length : null;
  const kontrolle = bt.faelle.find((f) => f.id.includes("kontrolle"));
  $("backtest-titel").textContent = `Das System hätte bei ${gewarnt.length} von ${ereignisse.length} historischen Ereignissen gewarnt`
    + (mittel != null ? ` – Preise danach im Mittel ${pct(mittel)} in 6 Monaten` : "")
    + (kontrolle ? (kontrolle.ampel >= 2 ? "; Kontrollfall mit Fehlalarm" : "; kein Fehlalarm im Kontrollfall") : "");
  $("backtest").innerHTML = `<table class="matrix"><thead><tr><th>Ereignis</th><th>Signal</th><th class="num">+3 M</th><th class="num">+6 M</th><th class="num">+12 M</th></tr></thead><tbody>
    ${bt.faelle.map((f) => { const v = f.preis.veraenderung || {};
      return `<tr><td><strong>${esc(f.titel)}</strong><br><span class="klein">Stichtag ${datum(f.stichtag)} · ${f.signale.length} Signale${(f.messungen || []).length ? " · gemessen: " + f.messungen.filter((m) => m.wert != null).slice(0, 3).map((m) => `${esc(m.region)} ${zahl(m.wert, m.einheit === "°C" ? 1 : 0)} ${esc(m.einheit)}`).join(", ") : ""}</span></td><td>${status(f.ampel)}</td>
      <td class="num">${pct(v["3"])}</td><td class="num">${pct(v["6"])}</td><td class="num">${pct(v["12"])}</td></tr>`; }).join("")}
    </tbody></table><p class="fussnote">Nur Messdaten bis zum Stichtag, ohne Prognose. Preisveränderung des IMF-Monatsmittels gegenüber dem Vormonat des Stichtags.</p>`;
}

/* ---------------- Anhang ---------------- */
function renderAnhang() {
  const e = S.lage.enso;
  $("enso").innerHTML = e
    ? `<p><strong>${esc(e.label)}</strong> · Oceanic Niño Index ${zahl(e.anomalie, 1)} °C (Saison ${esc(e.saison)}). El Niño begünstigt Trockenheit in Vietnam,
       Indonesien und Mittelamerika, La Niña Nässe in Kolumbien und Trockenheit im Süden Brasiliens.</p>`
    : `<p class="leer">ENSO-Index nicht verfügbar.</p>`;
  $("quellen").innerHTML = S.lage.quellen_status.map((q) =>
    `<li><span aria-label="${q.ok ? "verfügbar" : "Fehler"}">${q.ok ? "✓" : "✕"}</span><span>${esc(q.name)}</span><span class="klein">${esc(q.hinweis)}</span></li>`).join("");
}

function nummerieren() {
  let n = 0;
  document.querySelectorAll(".exhibit").forEach((ex) => {
    if (ex.hidden) return;
    ex.querySelector(".nr").textContent = `Abbildung ${++n}`;
  });
}

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => location.reload());
start();
