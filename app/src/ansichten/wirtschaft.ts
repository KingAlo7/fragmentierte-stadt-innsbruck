// Ansicht Wirtschaft (Phase E): Betriebe nach Umsatz oder Ergebnis, Summen und Prüfung gegen die Gesamtrechnung, Konsum je
// Zweck, Lieferungen zwischen den Branchen im Gebiet, Gemeinden (Kommunalsteuer simuliert, Finanzen amtlich).
import type { MapLayerMouseEvent } from 'maplibre-gl';
import { laden, modellPfad, absolut } from '../daten';
import { bilanzHtml, euro } from '../bilanz';
import { type Ansicht, entfernen, knoepfe, esc } from './basis';

interface Wirtschaft {
  jahr: number; stufe: string; einwohner: number;
  summe: { umsatz: number; produktionswert: number; wertschoepfung: number; personal: number; ueberschuss: number; vorleistungen: number; vorleistungen_regional: number };
  konsum: { gruppe: number; name: string; bewohner_brutto: number; lokal: number; umsatz_netto_gebiet: number }[];
  gaeste: { naechtigungen?: number; tagesgaeste?: number; ausgaben_brutto?: number };
  lieferungen: { branchen: string[]; matrix_eur: number[][]; regionalquote: Record<string, number> };
  gemeinden: Record<string, { arbeitsplaetze: number; umsatz: number; lohnsumme: number; kommunalsteuer_simuliert: number;
    amtlich?: { einnahmen: number; ausgaben: number; gemeindeabgaben: number; ertragsanteile: number; schulden: number; einwohner: number } }>;
  pruefung: { uebertragen: boolean; jahr_vgr: number; abteilungen: Record<string, { betriebe: number; arbeitsplaetze: number; umsatz: number; produktionswert: number; von_oben: number; verhaeltnis: number }>;
    branchen: Record<string, { produktionswert: number; von_oben: number; verhaeltnis: number | null }>; betriebe_mit_verlust: number; betriebe: number };
}

const ABTEILUNG: Record<string, string> = { '45': 'Kfz-Handel, Werkstätten', '47': 'Einzelhandel', '55': 'Beherbergung', '56': 'Gastronomie',
  '59': 'Kino', '79': 'Reisebüros', '90': 'Theater, Kunst', '91': 'Museen, Zoo', '93': 'Sport, Freizeit', '96': 'Friseur, Kosmetik' };
// Ergebnis: zwei Pole (Blau Überschuss, Rot Verlust) mit grauer Mitte
const DIVERGENT = ['interpolate', ['linear'], ['/', ['coalesce', ['get', 'ueberschuss'], 0], ['max', ['coalesce', ['get', 'umsatz'], 1], 1]],
  -0.3, '#c8312f', -0.05, '#f4a3a3', 0, '#d9d9d9', 0.05, '#84b9f3', 0.3, '#1b64be'];
const zahl = (x: number) => Math.round(x).toLocaleString('de-AT');
// kurze Namen der Konsumzwecke für die Balken (voller Name im Tooltip)
const kurz = (n: string) => { const t = n.replace(/ inkl\..*| f\. d\. .*|dienstleistungen$/i, '').trim(); return t.length > 24 ? t.slice(0, 23) + '…' : t; };
const dez = (x: number) => x.toLocaleString('de-AT', { maximumFractionDigits: 2 });

function lieferTabelle(l: Wirtschaft['lieferungen']): string {
  const max = Math.max(...l.matrix_eur.flat(), 1);
  let s = '<table class="tab matrix"><tr><th>von \\ an</th>' + l.branchen.map((b) => `<th>${esc(b)}</th>`).join('') + '</tr>';
  l.matrix_eur.forEach((zeile, i) => {
    s += `<tr><th>${esc(l.branchen[i])}</th>` + zeile.map((v, j) => {
      const a = v / max;
      return `<td title="${esc(l.branchen[i])} an ${esc(l.branchen[j])}: ${euro(v)}" style="background:rgba(37,125,224,${(0.08 + 0.9 * Math.sqrt(a)).toFixed(2)});color:${a > 0.3 ? '#fff' : 'inherit'}">${v >= 1e6 ? Math.round(v / 1e6) : ''}</td>`;
    }).join('') + '</tr>';
  });
  return s + '</table>';
}

export const wirtschaft: Ansicht = {
  id: 'wirtschaft', titel: 'Wirtschaft', ebenen: ['wirtschaft'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'wirtschaft'),
  async an(k) {
    const w = await laden<Wirtschaft>(k.m, 'wirtschaft.json');
    k.karte.addSource('ans-wi', { type: 'vector', url: 'pmtiles://' + absolut(modellPfad(k.m.id, 'betriebe.pmtiles')) });
    const radius = ['interpolate', ['linear'], ['zoom'], 11, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'umsatz'], 0]], 0, 1.2, 10000, 9],
      16, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'umsatz'], 0]], 0, 3, 10000, 26]];
    let merkmal = 'ergebnis';
    const farbe = () => (merkmal === 'ergebnis' ? DIVERGENT : '#257de0');
    k.karte.addLayer({ id: 'ans-wi', type: 'circle', source: 'ans-wi', 'source-layer': 'betriebe',
      paint: { 'circle-color': farbe() as never, 'circle-opacity': 0.85, 'circle-stroke-color': '#fff', 'circle-stroke-width': 0.8, 'circle-radius': radius as never } });
    const legende = () => {
      k.legende.innerHTML = merkmal === 'ergebnis'
        ? `<div><b>Ergebnis je Betrieb</b> (Überschuss in % des Umsatzes), Fläche ∝ Umsatz</div>
           <div class="rampe" style="background:linear-gradient(90deg,#c8312f,#f4a3a3,#d9d9d9,#84b9f3,#1b64be)"></div>
           <div class="rampe-text"><span>−30 % Verlust</span><span>0</span><span>+30 % Überschuss</span></div>`
        : `<div><b>Umsatz je Betrieb</b>, Fläche ∝ Umsatz (netto, Jahr)</div>`;
      k.legende.innerHTML += `<div class="leg-notiz">Simuliert (Stufe ${esc(w.stufe)}); Grundlage: Konsum aus den Tagesplänen bzw. Produktionswert je Arbeitsplatz, Gesamtrechnung ${w.pruefung.jahr_vgr}.</div>`;
    };
    k.steuerung.appendChild(knoepfe([['ergebnis', 'Ergebnis'], ['umsatz', 'Umsatz']], merkmal, (v) => {
      merkmal = v; k.karte.setPaintProperty('ans-wi', 'circle-color', farbe() as never); legende();
    }));
    const s = w.summe; const pr = w.pruefung;
    const abt = Object.entries(pr.abteilungen).sort((a, b) => b[1].von_oben - a[1].von_oben);
    const konsum = [...w.konsum].sort((a, b) => b.umsatz_netto_gebiet - a.umsatz_netto_gebiet).slice(0, 10);
    const kmax = Math.max(...konsum.map((x) => x.umsatz_netto_gebiet), 1);
    const gem = Object.entries(w.gemeinden).sort((a, b) => b[1].arbeitsplaetze - a[1].arbeitsplaetze);
    const panel = document.createElement('div');
    panel.innerHTML = `
      <table class="tab"><tr><td>Umsatz der Betriebe</td><td>${euro(s.umsatz)}</td></tr><tr><td>Produktionswert</td><td>${euro(s.produktionswert)}</td></tr>
      <tr><td>Wertschöpfung</td><td>${euro(s.wertschoepfung)} (${zahl(s.wertschoepfung / w.einwohner)} € je Einwohner)</td></tr>
      <tr><td>Personalaufwand</td><td>${euro(s.personal)}</td></tr><tr><td>Vorleistungen aus dem Gebiet</td><td>${Math.round(100 * s.vorleistungen_regional / Math.max(s.vorleistungen, 1))} %</td></tr>
      <tr><td>Betriebe mit Verlust</td><td>${zahl(pr.betriebe_mit_verlust)} von ${zahl(pr.betriebe)}</td></tr></table>
      <h4>Prüfung gegen die Gesamtrechnung</h4>
      <p class="klein">Vom Konsum bestimmte Abteilungen: simulierter Produktionswert geteilt durch Arbeitsplätze × Produktionswert je Arbeitsplatz in Österreich (1 = wie im Landesmittel). Die übrigen Branchen folgen der Gesamtrechnung per Konstruktion.</p>
      <table class="tab">${abt.map(([c, v]) => `<tr><td>${esc(ABTEILUNG[c] ?? c)}</td><td>${zahl(v.arbeitsplaetze)} AP</td><td><b>${dez(v.verhaeltnis)}</b></td></tr>`).join('')}</table>
      <h4>Konsum im Gebiet (netto, größte Zwecke)</h4>
      <div class="balken">${konsum.map((x) => `<div title="${esc(x.name)}: ${euro(x.umsatz_netto_gebiet)}"><span>${esc(kurz(x.name))}</span><b style="width:${(100 * x.umsatz_netto_gebiet) / kmax}%;background:#257de0"></b><em>${zahl(x.umsatz_netto_gebiet / 1e6)} Mio.</em></div>`).join('')}</div>
      ${w.gaeste.naechtigungen ? `<p class="klein">Dazu Gäste: ${zahl(w.gaeste.naechtigungen)} Nächtigungen, ${zahl(w.gaeste.tagesgaeste ?? 0)} Tagesgäste, ${euro(w.gaeste.ausgaben_brutto ?? 0)} Ausgaben.</p>` : ''}
      <h4>Lieferungen zwischen Branchen im Gebiet (Mio. €)</h4>${lieferTabelle(w.lieferungen)}
      <p class="klein">Regionaler Anteil der Vorleistungen nach FLQ (Flegg und Webber); Branchen nach ÖNACE A*10.</p>
      <h4>Gemeinden</h4><table class="tab"><tr><th></th><th>Kommunalsteuer simuliert</th><th>Gemeindeabgaben 2019 (amtlich)</th></tr>
      ${gem.map(([n, g]) => `<tr><td>${esc(n)}</td><td>${euro(g.kommunalsteuer_simuliert)}</td><td>${g.amtlich ? euro(g.amtlich.gemeindeabgaben) : '–'}</td></tr>`).join('')}</table>
      <p class="klein">Kommunalsteuer = 3 % der simulierten Bruttolohnsumme der Betriebe. Amtlich nur die Summe aller Gemeindeabgaben (einschließlich Grundsteuer) des Jahres 2019; die Kommunalsteuer allein ist offen nicht ausgewiesen.</p>`;
    k.steuerung.appendChild(panel);
    legende();
    k.karte.on('click', 'ans-wi', (e: MapLayerMouseEvent) => {
      const p = e.features?.[0]?.properties; if (!p) return;
      k.inspektor(p.name || p.typ, `<p class="lage">${esc(p.typ)} · ${esc(p.branche)} · ${p.arbeitsplaetze} Arbeitsplätze · ${esc(p.gemeinde)}</p>${bilanzHtml(p)}`);
    });
  },
  aus(k) { entfernen(k.karte, 'ans-wi'); },
};
