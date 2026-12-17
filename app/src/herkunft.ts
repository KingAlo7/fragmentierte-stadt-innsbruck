// „Herkunft der Daten“: die Gütetabelle des Stadtmodells als nach Themen gruppierte, aufklappbare Karten.
// Jede Zeile hat Stufen (A amtlich … S Spielmechanik), Quelle und Güte; „Bekannte Schwäche“ gehört zur Zeile davor.
import type { ModellMeta, GueteZeile } from './daten';
import { STUFE } from './farben';
import { esc } from './ansichten/basis';

const THEMEN: [string, RegExp][] = [
  ['Grundlagen', /^(Grenzen|Landnutzung|Gebäude|Flächenwidmung)/],
  ['Bevölkerung', /^(Einwohner|Bevölkerung|Alter|Haushalte|Wohnungen|Synthetische)/],
  ['Arbeit', /^(Betriebe|Erwerbs)/],
  ['Wirtschaft', /^(Wirtschaft:|Gemeindefinanzen)/],
  ['Wohnungsmarkt', /^Wohnungsmarkt/],
  ['Verkehr', /^(Verkehrsmittel|Verkehrssimulation|Wirtschaftsverkehr|Lkw|Linienbusse|Touristen|Erreichbarkeit|Prüfung Öffi)/],
  ['Frühere Modelle', /^Verkehrsmodell \(Kfz\)/],
  ['Stichproben', /^Stichprobe/],
];
const NOTIZ: Record<string, string> = { 'Frühere Modelle': 'Wird in keiner Ansicht mehr gezeigt; abgelöst durch die Verkehrssimulation.' };

interface Eintrag { z: GueteZeile; schwaechen: GueteZeile[] }

const badges = (s: string) => s.split('/').map((x) => x.trim()).filter((x) => STUFE[x])
  .map((x) => `<span class="stufe s-${esc(x)}" title="${esc(STUFE[x])}">${esc(x)}</span>`).join('') || '<span class="stufe">–</span>';

/** Zahlen und Prüfwerte im Gütetext etwas hervorheben (R², Prozent, Verhältnisse), sonst Klartext. */
const guete = (t: string) => esc(t).replace(/(R² ?[\d.,]+|[-+]?\d+(?:[.,]\d+)? ?%)/g, '<b>$1</b>');

export function herkunftHtml(m: ModellMeta): string {
  // Schwächen an die Zeile davor hängen
  const eintraege: Eintrag[] = [];
  for (const z of m.guete) {
    if (z.ebene.startsWith('Bekannte Schwäche') && eintraege.length) eintraege.at(-1)!.schwaechen.push(z);
    else eintraege.push({ z, schwaechen: [] });
  }
  const gruppen = new Map<string, Eintrag[]>();
  for (const e of eintraege) {
    const t = THEMEN.find(([, r]) => r.test(e.z.ebene))?.[0] ?? 'Weitere';
    if (!gruppen.has(t)) gruppen.set(t, []);
    gruppen.get(t)!.push(e);
  }
  // Übersicht: wie viele Datensätze je Stufe
  const zahl: Record<string, number> = {};
  for (const e of eintraege) for (const s of new Set(e.z.stufe.split('/').map((x) => x.trim()))) if (STUFE[s]) zahl[s] = (zahl[s] ?? 0) + 1;
  const uebersicht = `<div class="hk-stufen">${Object.keys(STUFE).map((s) => `<span title="${esc(STUFE[s])}"><span class="stufe s-${s}">${s}</span>${esc(STUFE[s])}<b>${zahl[s] ?? 0}</b></span>`).join('')}</div>`;
  const reihenfolge = [...THEMEN.map(([t]) => t), 'Weitere'].filter((t) => gruppen.has(t));
  const karten = reihenfolge.map((t) => {
    const liste = gruppen.get(t)!;
    const n = liste.reduce((a, e) => a + e.schwaechen.length, 0);
    return `<div class="hk-thema"><h3>${esc(t)}${n ? ` <span class="hk-warn" title="bekannte Schwächen">${n} Schwäche${n > 1 ? 'n' : ''}</span>` : ''}</h3>
      ${NOTIZ[t] ? `<p class="klein">${esc(NOTIZ[t])}</p>` : ''}
      ${liste.map(({ z, schwaechen }) => `<details class="hk">
        <summary><span class="hk-badges">${badges(z.stufe)}</span><span class="hk-titel">${esc(z.ebene)}</span>${schwaechen.length ? '<span class="hk-punkt" title="bekannte Schwäche">!</span>' : ''}</summary>
        <div class="hk-inhalt">
          <div class="hk-feld"><span>Quelle</span><p>${esc(z.quelle)}</p></div>
          ${z.guete ? `<div class="hk-feld"><span>Güte</span><p>${guete(z.guete)}</p></div>` : ''}
          ${schwaechen.map((s) => `<div class="hk-schwaeche"><b>Bekannte Schwäche: ${esc(s.quelle)}</b><p>${esc(s.guete)}</p></div>`).join('')}
        </div></details>`).join('')}</div>`;
  }).join('');
  return uebersicht + karten
    + `<p class="klein hk-fuss">Stadtmodell Schema ${m.schema} · erstellt ${esc(m.erstellt)} · ${esc(m.commit)}</p>`;
}
