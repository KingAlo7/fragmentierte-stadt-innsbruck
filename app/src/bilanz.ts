// Jahresbilanz eines Betriebs (Phase E) aus den Eigenschaften der Betriebskacheln: Umsatz, Wareneinsatz, Vorleistungen,
// Personal, Abschreibungen, Abgaben, Überschuss. Als Tabelle mit einem Balken je Posten (Anteil am Umsatz).
import { esc } from './ansichten/basis';

export interface BilanzWerte {
  umsatz?: number; umsatz_konsum?: number; wareneinsatz?: number; produktionswert?: number; vorleistungen?: number; davon_miete?: number;
  vorleistungen_regional?: number; personal?: number; abschreibungen?: number; abgaben?: number; ueberschuss?: number;
  absatz_betriebe_gebiet?: number; kunden_tag?: number; konsumanteil?: number; quelle_umsatz?: string; abteilung?: string; arbeitsplaetze?: number;
}

export const euro = (x: number) => {
  const a = Math.abs(x);
  const t = a >= 1e9 ? (x / 1e9).toLocaleString('de-AT', { maximumFractionDigits: 2 }) + ' Mrd. €'
    : a >= 1e6 ? (x / 1e6).toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' Mio. €'
      : Math.round(x / 1e3).toLocaleString('de-AT') + ' Tsd. €';
  return t;
};

export function bilanzHtml(p: BilanzWerte): string {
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
    : `Produktionswert je Arbeitsplatz der Branche (Gesamtrechnung)${n(p.konsumanteil) > 0 ? `, davon ${Math.round(100 * n(p.konsumanteil))} % Konsum` : ''}`;
  return `<h4>Jahresbilanz (simuliert)</h4><table class="tab bilanz">
    <tr><td><b>Umsatz (netto)</b></td><td class="zahl"><b>${euro(umsatz)}</b></td><td></td></tr>
    ${posten.filter((x) => x[2]).map(([t, v]) => zeile(t, v)).join('')}
    <tr class="summe"><td><b>${ue >= 0 ? 'Überschuss' : 'Verlust'}</b></td><td class="zahl"><b style="color:${ue >= 0 ? '#1b64be' : '#c8312f'}">${ue >= 0 ? '' : '− '}${euro(Math.abs(ue))}</b></td><td></td></tr></table>
    <p class="klein">Umsatz ${herkunft}. Vorleistungen nach der Input-Output-Tabelle; ${euro(n(p.vorleistungen_regional))} davon bei Betrieben im Gebiet.
    ${n(p.absatz_betriebe_gebiet) > 0 ? `Lieferungen an andere Betriebe im Gebiet: ${euro(n(p.absatz_betriebe_gebiet))}.` : ''}</p>`;
}
