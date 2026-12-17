// Jahresbilanz eines Betriebs (Phase E) aus den Eigenschaften der Betriebskacheln: Umsatz, Wareneinsatz, Vorleistungen,
// Personal, Abschreibungen, Abgaben, Überschuss. Als Tabelle mit einem Balken je Posten (Anteil am Umsatz).
import { esc } from './ansichten/basis';
import { laden, type ModellMeta } from './daten';

/** Kennzahlen je Beschäftigtem einer Abteilung oder Branche (wirtschaft.json), Grundlage der Schätzung. */
export interface Kennzahl {
  name: string; quelle: string; produktionswert_je_arbeitsplatz: number; umsatz_je_arbeitsplatz: number; personal_je_arbeitsplatz: number;
  vorleistungsquote: number; abschreibungsquote: number; abgabenquote: number;
}
export interface Herleitung { kennzahlen?: Record<string, Kennzahl>; gaeste?: { naechtigungen?: number; beherbergung_je_naechtigung_netto?: number } }
const cache = new Map<string, Promise<Herleitung | null>>();
/** Kennzahlen der Wirtschaft eines Stadtmodells (einmal je Stadt geladen). */
export function herleitungLaden(m: ModellMeta): Promise<Herleitung | null> {
  if (!m.ebenen.some((e) => e.id === 'wirtschaft')) return Promise.resolve(null);
  if (!cache.has(m.id)) cache.set(m.id, laden<Herleitung>(m, 'wirtschaft.json').catch(() => null));
  return cache.get(m.id)!;
}

export interface BilanzWerte {
  umsatz?: number; umsatz_konsum?: number; wareneinsatz?: number; produktionswert?: number; vorleistungen?: number; davon_miete?: number;
  vorleistungen_regional?: number; personal?: number; abschreibungen?: number; abgaben?: number; ueberschuss?: number;
  absatz_betriebe_gebiet?: number; kunden_tag?: number; konsumanteil?: number; quelle_umsatz?: string; abteilung?: string; arbeitsplaetze?: number;
  kz?: string; umsatz_gaeste?: number; zimmer?: number; herleitung?: string; typ?: string;
}

const tsd = (x: number) => Math.round(x).toLocaleString('de-AT');
const proz = (x: number) => (100 * x).toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' %';

/** Aufschlüsselung: woher jede Zahl der Bilanz kommt (Arbeitsplätze, Umsatz, Personal, Vorleistungen …). */
export function herleitungHtml(p: BilanzWerte, h: Herleitung | null | undefined): string {
  const n = (x: unknown) => Number(x ?? 0);
  const ap = n(p.arbeitsplaetze);
  const k = p.kz ? h?.kennzahlen?.[p.kz] : undefined;
  const zeilen: [string, string][] = [];
  zeilen.push(['Arbeitsplätze', `${ap}: ${esc(p.herleitung || 'typische Größe der Art')}`]);
  const kzText = k ? `${esc(p.kz!)}${k.name ? ' ' + esc(k.name) : ''} (${esc(k.quelle)})` : esc(p.kz ?? '');
  if (p.quelle_umsatz === 'konsum') {
    const gaeste = n(p.umsatz_gaeste); const bew = Math.max(0, n(p.umsatz_konsum) - gaeste);
    let t = `${euro(n(p.umsatz))} aus Ausgaben: Bewohner und Umland ${euro(bew)}, verteilt auf alle Betriebe dieser Art nach den simulierten Besuchen `
      + `(${tsd(n(p.kunden_tag))} am Stichtag) und einem Grundgewicht je Arbeitsplatz`;
    if (gaeste > 0) t += `; Gäste ${euro(gaeste)}`;
    if (n(p.zimmer) > 0 && h?.gaeste?.beherbergung_je_naechtigung_netto)
      t += ` (Beherbergung: ${tsd(n(h.gaeste.naechtigungen))} Nächtigungen × ${h.gaeste.beherbergung_je_naechtigung_netto.toLocaleString('de-AT')} € je Nacht laut LSE 2024 und Tourismusstatistik, verteilt nach Zimmern: ${tsd(n(p.zimmer))})`;
    zeilen.push(['Umsatz', t]);
    if (k) zeilen.push(['zum Vergleich', `Umsatz je Beschäftigtem in Österreich, Abteilung ${kzText}: ${tsd(k.umsatz_je_arbeitsplatz)} € → für diesen Betrieb ${euro(k.umsatz_je_arbeitsplatz * ap)}`]);
  } else if (k) {
    zeilen.push(['Umsatz', `${ap} Arbeitsplätze × ${tsd(k.umsatz_je_arbeitsplatz)} € Umsatz je Beschäftigtem, ${kzText}`]);
  }
  if (n(p.wareneinsatz) > 0) zeilen.push(['Wareneinsatz', `Umsatz − Produktionswert (Handelsware): ${euro(n(p.wareneinsatz))}`]);
  if (k) {
    zeilen.push(['Produktionswert', p.quelle_umsatz === 'konsum' ? `${euro(n(p.produktionswert))} (Umsatz${n(p.wareneinsatz) > 0 ? ' × Handelsspanne' : ''})`
      : `${ap} × ${tsd(k.produktionswert_je_arbeitsplatz)} € je Beschäftigtem = ${euro(n(p.produktionswert))}`]);
    zeilen.push(['Personal', `${ap} × ${tsd(k.personal_je_arbeitsplatz)} € Personalaufwand je Beschäftigtem (einschließlich Arbeitgeberbeiträgen), ${kzText}`]);
    zeilen.push(['Vorleistungen', `Produktionswert × ${proz(k.vorleistungsquote)}; Aufteilung auf die Lieferbranchen nach der Input-Output-Tabelle 2021, davon Miete ${euro(n(p.davon_miete))}`]);
    zeilen.push(['Abschreibungen', `Produktionswert × ${proz(k.abschreibungsquote)} (Input-Output-Tabelle 2021)`]);
    if (k.abgabenquote > 0) zeilen.push(['Abgaben', `Produktionswert × ${proz(k.abgabenquote)} (sonstige Produktionsabgaben)`]);
  }
  zeilen.push(['Überschuss', 'Produktionswert − Vorleistungen − Personal − Abschreibungen − Abgaben']);
  return `<details class="hk herleitung"><summary><span class="hk-titel">Wie ist das geschätzt?</span></summary><div class="hk-inhalt">`
    + zeilen.map(([t, v]) => `<div class="hk-feld"><span>${esc(t)}</span><p>${v}</p></div>`).join('')
    + `<p class="klein">Simuliert, nicht die echte Bilanz des Betriebs: Kennzahlen gelten für den Durchschnitt der Abteilung in Österreich.</p></div></details>`;
}

export const euro = (x: number) => {
  const a = Math.abs(x);
  const t = a >= 1e9 ? (x / 1e9).toLocaleString('de-AT', { maximumFractionDigits: 2 }) + ' Mrd. €'
    : a >= 1e6 ? (x / 1e6).toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' Mio. €'
      : Math.round(x / 1e3).toLocaleString('de-AT') + ' Tsd. €';
  return t;
};

export function bilanzHtml(p: BilanzWerte, h?: Herleitung | null): string {
  if (p.umsatz == null || Number.isNaN(Number(p.umsatz))) return '';
  const n = (x: unknown) => Number(x ?? 0);
  const umsatz = n(p.umsatz);
  const posten: [string, number, boolean][] = [
    ['Wareneinsatz (Handel)', n(p.wareneinsatz), n(p.wareneinsatz) > 0],
    ['Vorleistungen', n(p.vorleistungen), true],
    ['  davon Miete, Grundstücke', n(p.davon_miete), true],
    ['Personal', n(p.personal), true],
    ['Abschreibungen', n(p.abschreibungen), true],
    ['Abgaben', n(p.abgaben), n(p.abgaben) > 0],
  ];
  const ue = n(p.ueberschuss);
  const zeile = (t: string, v: number, minus = true) =>
    `<tr><td>${esc(t)}</td><td class="zahl">${minus ? '− ' : ''}${euro(v)}</td><td><b class="anteil" style="width:${Math.min(100, (100 * v) / Math.max(umsatz, 1))}%"></b></td></tr>`;
  const herkunft = p.quelle_umsatz === 'konsum'
    ? `aus dem simulierten Konsum (${n(p.kunden_tag).toLocaleString('de-AT')} Besuche am Stichtag aus den Tagesplänen${p.abteilung ? `, Abteilung ${esc(p.abteilung)}` : ''})`
    : `Umsatz und Produktionswert je Beschäftigtem der Abteilung${n(p.konsumanteil) > 0 ? `, davon ${Math.round(100 * n(p.konsumanteil))} % Konsum` : ''}`;
  return `<h4>Jahresbilanz (simuliert)</h4><table class="tab bilanz">
    <tr><td><b>Umsatz (netto)</b></td><td class="zahl"><b>${euro(umsatz)}</b></td><td></td></tr>
    ${posten.filter((x) => x[2]).map(([t, v]) => zeile(t, v)).join('')}
    <tr class="summe"><td><b>${ue >= 0 ? 'Überschuss' : 'Verlust'}</b></td><td class="zahl"><b style="color:${ue >= 0 ? '#1b64be' : '#c8312f'}">${ue >= 0 ? '' : '− '}${euro(Math.abs(ue))}</b></td><td></td></tr></table>
    <p class="klein">Umsatz ${herkunft}. Vorleistungen nach der Input-Output-Tabelle; ${euro(n(p.vorleistungen_regional))} davon bei Betrieben im Gebiet.
    ${n(p.absatz_betriebe_gebiet) > 0 ? `Lieferungen an andere Betriebe im Gebiet: ${euro(n(p.absatz_betriebe_gebiet))}.` : ''}</p>${herleitungHtml(p, h)}`;
}
