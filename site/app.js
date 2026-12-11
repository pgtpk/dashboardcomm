/* Agrar-Frühwarnsystem – Dashboard (statisch, liest data/*.json) */
"use strict";

const STUFE = [
  { label: "Unauffällig", ico: "✓" },
  { label: "Beobachten", ico: "!" },
  { label: "Warnung", ico: "▲" },
  { label: "Kritisch", ico: "‼" },
];
const STATUS_VAR = ["--good", "--warning", "--serious", "--critical"];
const ROHSTOFF_VAR = { 1: "--series-1", 2: "--series-2" };
const SERIE_VAR = { arabica: "--series-1", robusta: "--series-3", olivenoel: "--series-2" };
const GDACS_TYP = { DR: "Dürre", TC: "Tropischer Wirbelsturm", FL: "Überschwemmung", WF: "Waldbrand", VO: "Vulkan", EQ: "Erdbeben" };
const ZEITRAUM = [["6M", 182], ["1J", 365], ["2J", 730], ["5J", 1826]];

const S = { lage: null, preise: {}, log: [], backtest: null, auswahl: null, zeitraum: "1J", karte: null, layer: null, chart: null };

const root = document.querySelector(".viz-root");
const css = (v) => getComputedStyle(root).getPropertyValue(v).trim();
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const zahl = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : Number(v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v) => (v == null ? "–" : `${v > 0 ? "▲ +" : v < 0 ? "▼ " : ""}${zahl(v, 1)} %`);
const datum = (iso) => (iso ? new Date(iso + (iso.length === 10 ? "T00:00:00" : "")).toLocaleDateString("de-DE") : "–");
const pill = (s) => `<span class="status s${s}"><span class="ico" aria-hidden="true">${STUFE[s].ico}</span>${STUFE[s].label}</span>`;
const rohstoff = () => S.lage.rohstoffe.find((r) => r.id === S.auswahl);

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
    $("banner").innerHTML = `<div class="banner demo">Noch keine Daten vorhanden. Bitte den Workflow „Täglicher Lauf“ in GitHub Actions starten.</div>`;
    return;
  }
  S.preise = (await json("data/preise.json", true)) || {};
  S.log = (await json("data/hypothesen_log.json", true)) || [];
  S.backtest = await json("data/backtest.json", true);
  S.auswahl = [...S.lage.rohstoffe].sort((a, b) => b.ampel - a.ampel || b.angebotsrisiko - a.angebotsrisiko)[0].id;
  renderStatisch();
  renderAuswahl();
}

/* ---------------- einmalig ---------------- */
function renderStatisch() {
  const L = S.lage;
  $("meta").innerHTML = `Stichtag <b>${datum(L.stichtag)}</b><br>Datenstand ${new Date(L.erstellt).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })} UTC`;
  let b = "";
  if (L.demo) b += `<div class="banner demo"><b>DEMO-DATEN.</b> Wetter, Preise und Ereignisse sind synthetisch erzeugt, um das Dashboard vorzuführen. Echte Daten erscheinen nach dem ersten Lauf von „Täglicher Lauf“ in GitHub Actions.</div>`;
  if (L.beispiel_beschaffung) b += `<div class="banner info">Kontrakte, Mengen und Lieferanten sind <b>fiktive Beispieldaten</b> (<code>config/beschaffung_beispiel.yaml</code>). Für echte Auswertungen durch einen Export aus dem Einkaufssystem ersetzen.</div>`;
  $("banner").innerHTML = b;

  $("zeitraum").innerHTML = ZEITRAUM.map(([k]) => `<button type="button" data-z="${k}" aria-pressed="${k === S.zeitraum}">${k}</button>`).join("");
  $("zeitraum").onclick = (e) => {
    const z = e.target.dataset.z;
    if (!z) return;
    S.zeitraum = z;
    [...$("zeitraum").children].forEach((x) => x.setAttribute("aria-pressed", x.dataset.z === z));
    renderPreis();
  };
  $("legende").innerHTML =
    STUFE.map((s, i) => `<span>${pill(i)}</span>`).join("") +
    `<span>Kreisgröße = Anteil an der Weltproduktion</span><span>◆ GDACS-Meldung</span>`;
  renderBilanz();
  renderBacktest();
  renderEnso();
  renderQuellen();
}

/* ---------------- je Auswahl ---------------- */
function renderAuswahl() {
  renderKacheln();
  renderKarte();
  renderHypothese();
  renderPreis();
  renderKalender();
  renderRegionen();
}

function renderKacheln() {
  const kacheln = S.lage.rohstoffe.map((r) => {
    const ref = r.markt.reihen.find((x) => x.id === r.markt.referenz);
    const kz = ref && ref.kennzahlen;
    const h = r.hypothese;
    return `<button type="button" class="kachel" data-id="${r.id}" aria-pressed="${r.id === S.auswahl}">
      <div class="name"><span class="punkt" style="background:var(${ROHSTOFF_VAR[r.farbe_slot]})"></span>${esc(r.name)}
        <span style="margin-left:auto">${pill(r.ampel)}</span></div>
      <div class="zahl">${zahl(r.angebotsrisiko, 1)}</div>
      <div class="zeile">Angebotsrisiko · gewichtete % der Weltproduktion unter Stress</div>
      <div class="zeile">${esc(ref ? ref.name : "Preis")}: <b>${kz ? zahl(kz.wert, kz.wert > 1000 ? 0 : 1) : "–"}</b> ${esc(ref ? ref.einheit : "")}
        ${kz ? `· ${pct(kz.veraenderung_kurz)} (${esc(kz.label_kurz)})` : ""}</div>
      <div class="zeile">${h ? `Hypothese aktiv · Konfidenz <b>${esc(h.konfidenz)}</b> · ${esc(h.eingepreist.status === "offen" ? "noch nicht eingepreist" : h.eingepreist.status + " eingepreist")}` : "Keine aktive Hypothese"}</div>
    </button>`;
  });
  $("kacheln").innerHTML = kacheln.join("");
  $("kacheln").onclick = (e) => {
    const k = e.target.closest(".kachel");
    if (!k) return;
    S.auswahl = k.dataset.id;
    renderAuswahl();
  };
  $("filter").innerHTML = S.lage.rohstoffe.map((r) => `<button type="button" data-id="${r.id}" aria-pressed="${r.id === S.auswahl}">${esc(r.name)}</button>`).join("");
  $("filter").onclick = (e) => {
    if (!e.target.dataset.id) return;
    S.auswahl = e.target.dataset.id;
    renderAuswahl();
  };
}

function renderKarte() {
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
  const r = rohstoff();
  const pts = [];
  [...r.regionen].sort((a, b) => b.gewicht - a.gewicht).forEach((g) => {
    const messung = (g.messungen || []).map((m) =>
      `<li>${esc(m.name)}: <b>${m.wert == null ? "–" : zahl(m.wert, m.einheit === "°C" ? 1 : 0)}</b> ${m.wert == null ? "" : esc(m.einheit)}${m.hinweis ? ` <i>(${esc(m.hinweis)})</i>` : ""}</li>`).join("");
    L.circleMarker([g.lat, g.lon], {
      radius: 5 + Math.sqrt(g.gewicht) * 2.4, color: css("--surface-1"), weight: 2,
      fillColor: css(STATUS_VAR[g.stufe]), fillOpacity: 0.9,
    }).bindPopup(`<b>${esc(g.name)}</b>${g.sorte ? ` · ${esc(g.sorte)}` : ""}<br>Anteil Weltproduktion ≈ ${g.gewicht} %<br>${pill(g.stufe)}
      ${messung ? `<ul style="padding-left:16px;margin:6px 0 0">${messung}</ul>` : `<br><i>Aktuell keine verwundbare Phase.</i>`}
      ${g.daten ? "" : "<br><i>Keine Wetterdaten abrufbar.</i>"}`).addTo(S.layer);
    pts.push([g.lat, g.lon]);
  });
  (r.meldungen || []).forEach((m) => {
    L.marker([m.lat, m.lon], {
      icon: L.divIcon({ className: "", html: `<div style="width:14px;height:14px;transform:rotate(45deg);background:${css("--text-primary")};border:2px solid ${css("--surface-1")}"></div>`, iconSize: [14, 14] }),
    }).bindPopup(`<b>${esc(GDACS_TYP[m.typ] || m.typ)}</b> · Stufe ${esc(m.stufe)}<br>${esc(m.titel)}<br>${m.entfernung_km} km von ${esc(m.naechste_region)}<br><a href="${esc(m.link)}" target="_blank" rel="noopener">GDACS-Meldung</a>`).addTo(S.layer);
  });
  S.karte.fitBounds(pts, { padding: [30, 30], maxZoom: 4 });
  setTimeout(() => S.karte.invalidateSize(), 50);
}

function renderHypothese() {
  const r = rohstoff();
  const h = r.hypothese;
  if (!h) {
    const regeln = r.aktive_regeln.map((x) => esc(x.name)).join(", ");
    $("hypothesen").innerHTML = `<div class="leer">${pill(r.ampel)} Für <b>${esc(r.name)}</b> liegt aktuell keine Hypothese vor.<br><br>
      Aktive Prüfregeln in diesem Monat: ${regeln || "keine (keine verwundbare Phase)"}.</div>`;
    return;
  }
  const exp = h.exposure;
  const expTab = exp.kontrakte.length
    ? `<table><thead><tr><th>Kontrakt</th><th>Lieferant</th><th class="num">t/Jahr</th><th>Preisbindung bis</th></tr></thead><tbody>${exp.kontrakte
        .map((k) => `<tr><td>${esc(k.id)} ${esc(k.artikel)}</td><td>${esc(k.lieferant)}</td><td class="num">${zahl(k.menge_t_jahr)}</td><td>${datum(k.preis_fix_bis)}${k.abgelaufen ? " (abgelaufen)" : ""}</td></tr>`)
        .join("")}</tbody></table>`
    : `<p class="leer">Keine Kontrakte mit Preisbindungsende im Wirkfenster.</p>`;
  $("hypothesen").innerHTML = `<article class="hyp">
    <div class="hyp-kopf"><h3>${esc(h.titel)}</h3>${pill(h.stufe)}</div>
    <p class="kern">${esc(h.kernaussage)}</p>
    <div class="chips">
      <div class="chip"><span class="lbl">Richtung</span>▲ ${esc(h.richtung)}</div>
      <div class="chip"><span class="lbl">Größenordnung (indikativ)</span>${esc(h.ausmass)}</div>
      <div class="chip"><span class="lbl">Wirkung Einkaufspreis</span>${esc(h.zeitfenster.ek_text)}</div>
      <div class="chip"><span class="lbl">Konfidenz</span>${esc(h.konfidenz)}</div>
      <div class="chip"><span class="lbl">Marktreaktion</span>${esc({ offen: "noch nicht eingepreist", teilweise: "teilweise eingepreist", weitgehend: "weitgehend eingepreist", unbekannt: "unbekannt" }[h.eingepreist.status])}</div>
      <div class="chip"><span class="lbl">Exposure ${exp.beispieldaten ? '<span class="badge">Beispiel</span>' : ""}</span>${zahl(exp.menge_im_wirkfenster_t)} t (${exp.anteil_pct} %)</div>
    </div>
    <details open><summary>Kausalkette</summary><ol class="kette">${h.kausalkette.map((k) => `<li><b>${esc(k.schritt)}</b>${esc(k.text)}</li>`).join("")}</ol></details>
    <details open><summary>Maßnahmen für die Beschaffung</summary><ul>${h.massnahmen.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details>
    <details><summary>Gegenindikatoren – was gegen die Hypothese spricht</summary><ul>${h.gegenindikatoren.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details>
    <details><summary>Exposure: Kontrakte im Wirkfenster ${exp.beispieldaten ? '<span class="badge">fiktive Beispieldaten</span>' : ""}</summary>${expTab}</details>
    <details><summary>Konfidenz-Begründung &amp; Quellen</summary><ul>${h.konfidenz_gruende.map((g) => `<li>${esc(g)}</li>`).join("")}</ul>
      <p class="hinweis">${esc(h.ausmass_hinweis)}</p>
      <ul>${h.quellen.map((q) => `<li><a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.name)}</a></li>`).join("")}</ul></details>
  </article>`;
}

function renderPreis() {
  const r = rohstoff();
  const tage = ZEITRAUM.find((z) => z[0] === S.zeitraum)[1];
  const reihen = S.preise[r.id] || {};
  const datasets = [];
  let quelle = [];
  let letzte = null;
  Object.entries(reihen).forEach(([id, rr]) => {
    const nutzeTag = rr.tag && tage <= 730;
    const daten = nutzeTag ? rr.tag : rr.monat;
    if (!daten) return;
    const ende = new Date(daten[daten.length - 1][0]);
    letzte = !letzte || ende > letzte ? ende : letzte;
    const grenze = new Date(ende.getTime() - tage * 864e5);
    datasets.push({
      label: `${rr.name} (${rr.einheit})`,
      data: daten.filter(([d]) => new Date(d) >= grenze).map(([d, v]) => ({ x: d, y: v })),
      borderColor: css(SERIE_VAR[id] || "--series-1"), backgroundColor: css(SERIE_VAR[id] || "--series-1"),
      borderWidth: 2, pointRadius: nutzeTag ? 0 : 2, pointHoverRadius: 5, tension: 0.15,
    });
    quelle.push(`${rr.name}: ${nutzeTag ? "Tagesschluss Terminkontrakt" : "Monatsmittel IMF"}`);
  });
  $("preis-titel").textContent = `Weltmarktpreis ${r.name}`;
  const refInfo = r.markt.reihen.map((x) => x.quelle).filter(Boolean);
  $("preis-quelle").textContent = (quelle.join(" · ") || "Keine Preisdaten verfügbar.") +
    (refInfo.length ? ` — Quelle: ${[...new Set(refInfo)].join("; ")}` : "") + (r.markt.hinweis ? ` — ${r.markt.hinweis}` : "");
  const signalTage = S.log.filter((e) => e.rohstoff === r.id).map((e) => e.erstellt);
  if (S.chart) S.chart.destroy();
  const text2 = css("--text-secondary");
  S.chart = new Chart($("preis-chart"), {
    type: "line",
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { type: "time", time: { tooltipFormat: "dd.MM.yyyy" }, grid: { display: false }, ticks: { color: text2, maxTicksLimit: 8 } },
        y: { grid: { color: css("--line") }, ticks: { color: text2, callback: (v) => zahl(v) }, border: { display: false } },
      },
      plugins: {
        legend: { display: datasets.length > 1, labels: { color: css("--text-primary"), boxWidth: 12, boxHeight: 2 } },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${zahl(c.parsed.y, 1)}` } },
      },
    },
    plugins: [{
      id: "markierungen",
      afterDraw(ch) {
        const { ctx, chartArea: a, scales: { x } } = ch;
        ctx.save();
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = css("--text-secondary");
        ctx.fillStyle = css("--text-secondary");
        ctx.font = "11px system-ui";
        signalTage.forEach((d) => {
          const px = x.getPixelForValue(new Date(d));
          if (px < a.left || px > a.right) return;
          ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
          ctx.fillText("Hypothese", px + 4, a.top + 11);
        });
        const act = ch.tooltip && ch.tooltip.getActiveElements();
        if (act && act.length) {
          ctx.setLineDash([]);
          ctx.strokeStyle = css("--text-primary");
          ctx.globalAlpha = 0.35;
          ctx.beginPath(); ctx.moveTo(act[0].element.x, a.top); ctx.lineTo(act[0].element.x, a.bottom); ctx.stroke();
        }
        ctx.restore();
      },
    }],
  });
}

function renderKalender() {
  const r = rohstoff();
  const jetzt = new Date(S.lage.stichtag).getMonth() + 1;
  const kuerzel = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
  const farbe = `var(${ROHSTOFF_VAR[r.farbe_slot]})`;
  $("kalender").innerHTML = r.kalender.map((g) => `<div class="kal-gruppe"><div class="titel">${esc(g.region_gruppe)}</div>
    <div class="kal" style="--c:${farbe}"><span></span>${kuerzel.map((k, i) => `<span class="m ${i + 1 === jetzt ? "jetzt" : ""}">${k}</span>`).join("")}
    ${g.phasen.map((p) => `<span class="phase" title="${esc(p.risiko)}">${esc(p.phase)}</span>${kuerzel.map((_, i) =>
      `<span class="zelle ${p.monate.includes(i + 1) ? "an" : ""} ${i + 1 === jetzt ? "jetzt" : ""}" title="${esc(p.phase)}: ${esc(p.risiko)}"></span>`).join("")}`).join("")}
    </div></div>`).join("") + `<p class="hinweis">Gerahmt: aktueller Monat. Details zum Risiko beim Überfahren der Felder.</p>`;
}

function renderRegionen() {
  const r = rohstoff();
  $("regionen-hinweis").textContent = `${r.name} · Weitergabe in Einkaufspreise: ${r.weitergabe.ek_monate[0]}–${r.weitergabe.ek_monate[1]} Monate · Marktpuffer: ${r.puffer.stufe}`;
  const zeilen = [...r.regionen].sort((a, b) => b.stufe - a.stufe || b.gewicht - a.gewicht).map((g) => `<tr>
    <td>${esc(g.name)}${g.sorte ? `<br><span class="hinweis">${esc(g.sorte)}</span>` : ""}</td>
    <td class="num">${g.gewicht} %</td>
    <td>${pill(g.stufe)}</td>
    <td>${(g.messungen || []).map((m) => `${esc(m.name)}: <b>${m.wert == null ? "–" : zahl(m.wert, m.einheit === "°C" ? 1 : 0) + " " + esc(m.einheit)}</b>${m.hinweis ? ` <span class="hinweis">(${esc(m.hinweis)})</span>` : ""}`).join("<br>") || '<span class="hinweis">keine verwundbare Phase</span>'}</td>
  </tr>`).join("");
  $("regionen").innerHTML = `<thead><tr><th>Region</th><th class="num">Anteil Welt</th><th>Stufe</th><th>Messwerte (Fenster inkl. 10-Tage-Prognose)</th></tr></thead><tbody>${zeilen}</tbody>`;
}

function renderBilanz() {
  const log = [...S.log].reverse();
  if (!log.length) {
    $("bilanz").innerHTML = `<p class="leer">Noch keine Hypothesen protokolliert. Jede Hypothese wird nach 30, 90 und 180 Tagen gegen den Weltmarktpreis geprüft.</p>`;
    return;
  }
  const n = (s) => log.filter((e) => e.status === s).length;
  const name = (id) => (S.lage.rohstoffe.find((r) => r.id === id) || { name: id }).name;
  $("bilanz").innerHTML = `<p class="hinweis">${log.length} Hypothesen · bestätigt ${n("bestätigt")} · widerlegt ${n("widerlegt")} · neutral ${n("neutral")} · offen/vorläufig ${n("offen") + n("vorläufig")}</p>
  <div class="tabelle-wrap"><table><thead><tr><th>Erstellt</th><th>Rohstoff</th><th>Auslöser</th><th>Max.</th><th class="num">+30 T</th><th class="num">+90 T</th><th class="num">+180 T</th><th>Status</th></tr></thead><tbody>
  ${log.slice(0, 15).map((e) => `<tr><td>${datum(e.erstellt)}</td><td>${esc(name(e.rohstoff))}</td><td>${esc(e.titel.split("–").slice(-1)[0].trim())}<br><span class="hinweis">${e.tage_aktiv} ${e.tage_aktiv === 1 ? "Tag" : "Tage"} aktiv · bei Erstellung ${esc(e.eingepreist_bei_erstellung)}</span></td>
    <td>${pill(e.stufe_max)}</td><td class="num">${pct(e.auswertung["30"])}</td><td class="num">${pct(e.auswertung["90"])}</td><td class="num">${pct(e.auswertung["180"])}</td><td>${esc(e.status)}</td></tr>`).join("")}
  </tbody></table></div><p class="hinweis">Bestätigt = Referenzpreis nach 90 Tagen mindestens +3 %; widerlegt = mindestens −3 %.</p>`;
}

function renderBacktest() {
  const bt = S.backtest;
  if (!bt || !bt.faelle) {
    $("backtest").innerHTML = `<p class="leer">Noch nicht berechnet. Der Backtest läuft automatisch mit dem ersten echten Lauf in GitHub Actions
      (Frost Brasilien 2021, Dürre Brasilien 2014, Olivenöl Spanien 2022/2023 und ein Kontrollfall).</p>`;
    return;
  }
  $("backtest").innerHTML = bt.faelle.map((f) => {
    const v = f.preis.veraenderung || {};
    return `<div class="bt"><div class="bt-kopf"><div><b>${esc(f.titel)}</b><br><span class="hinweis">Stichtag ${datum(f.stichtag)} · Wetterdaten ${esc(f.abdeckung)} Regionen</span></div>${pill(f.ampel)}</div>
      <p style="font-size:13px;margin:6px 0">${f.hypothese ? esc(f.hypothese.kernaussage) : "Keine Hypothese erzeugt."}</p>
      <div class="werte"><span>${esc(f.preis.name || "Preis")} ggü. ${datum(f.preis.referenz_monat).slice(3)}:</span>
        ${["1", "3", "6", "12"].map((k) => `<span>+${k} M <b>${pct(v[k])}</b></span>`).join("")}</div></div>`;
  }).join("") + `<p class="hinweis">Nur Messdaten bis zum Stichtag (ohne Prognose). Preis: IMF-Monatsmittel, Referenz = Vormonat.</p>`;
}

function renderEnso() {
  const e = S.lage.enso;
  if (!e) { $("enso").innerHTML = `<p class="leer">ENSO-Index nicht verfügbar.</p>`; return; }
  $("enso").innerHTML = `<div class="enso-wert">${zahl(e.anomalie, 1)} °C</div>
    <p style="margin:2px 0 8px"><b>${esc(e.label)}</b> · Oceanic Niño Index, Saison ${esc(e.saison)}</p>
    <p class="hinweis">${S.lage.rohstoffe.map((r) => esc(r.name)).join(" / ")}: ENSO verändert die Konfidenz passender Regeln
    (z. B. El Niño → Trockenheit Vietnam/Indonesien, La Niña → Nässe Kolumbien).</p>
    <p class="hinweis">Verlauf: ${(e.verlauf || []).slice(-6).map((x) => `${esc(x.saison)} ${zahl(x.anomalie, 1)}`).join(" · ")}</p>`;
}

function renderQuellen() {
  $("quellen").innerHTML = S.lage.quellen_status.map((q) =>
    `<li><span aria-label="${q.ok ? "verfügbar" : "Fehler"}">${q.ok ? "✓" : "✕"}</span><span>${esc(q.name)}</span><span class="hinweis">${esc(q.hinweis)}</span></li>`).join("");
}

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => location.reload());
start();
