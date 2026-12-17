// Ansicht Gebäude: Nutzung jedes Gebäudes in 3D (Mischnutzung: Nichtwohnen unten, Wohnen darüber), Filter nach Gruppe
// oder Kategorie (z. B. nur Volksschulen), Inspektor mit Adresse, Nutzungen, Haushalten und Tagesabläufen.
import type { ExpressionSpecification } from 'maplibre-gl';
import { modellPfad, absolut, type ModellMeta } from '../daten';
import { gebaeudeEbenen, gebaeudeKlick, gruppen } from '../gebaeude';
import { type Ansicht, entfernen, auswahl, esc } from './basis';

const kategorien = (m: ModellMeta) => (m as unknown as { gebaeude_kategorien?: Record<string, [string, number]> }).gebaeude_kategorien ?? {};
const zahl = (x: number) => Math.round(x).toLocaleString('de-AT');

export const gebaeude: Ansicht = {
  id: 'gebaeude', titel: 'Gebäude', ebenen: ['gebaeude'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'gebaeude') && Object.keys(kategorien(m)).length > 0,
  async an(k) {
    const gr = gruppen(k.m); const kat = kategorien(k.m);
    k.karte.addSource('ans-geb', { type: 'vector', url: 'pmtiles://' + absolut(modellPfad(k.m.id, 'gebaeude.pmtiles')) });
    let ids: string[] = [];
    const zeichnen = (filter?: ExpressionSpecification) => {
      for (const id of ids) if (k.karte.getLayer(id)) k.karte.removeLayer(id);
      ids = gebaeudeEbenen(k.karte, k.m, 'ans-geb', 'ans-geb', filter);
      gebaeudeKlick(k.karte, k.m, k.inspektor, ids);
    };
    if (k.karte.getZoom() < 14.5) k.karte.easeTo({ zoom: 15, pitch: 50, center: k.m.mitte });
    else if (k.karte.getPitch() < 30) k.karte.easeTo({ pitch: 50 });
    // Filter: Gruppe oder einzelne Kategorie (Treffer in der Nutzungsliste des Gebäudes)
    const je_gruppe: Record<string, number> = {};
    for (const [, [g, n]] of Object.entries(kat)) je_gruppe[g] = (je_gruppe[g] ?? 0) + n;
    const optionen: [string, string][] = [['', 'Alle Nutzungen'], ...Object.entries(gr).map(([g, v]) => [`g:${g}`, `${v.titel} (${zahl(je_gruppe[g] ?? 0)})`] as [string, string]),
      ...Object.entries(kat).filter(([n, [g]]) => g !== 'wohnen' && n !== 'Wohnen').sort((a, b) => a[0].localeCompare(b[0], 'de'))
        .map(([n, [, c]]) => [`k:${n}`, `· ${n} (${zahl(c)})`] as [string, string])];
    k.steuerung.appendChild(auswahl('Zeigen', optionen, '', (v) => {
      if (!v) zeichnen();
      else if (v.startsWith('g:')) {
        const g = v.slice(2);
        zeichnen((g === 'wohnen' ? ['>', ['coalesce', ['get', 'anteil_wohnen'], 0], 0] : ['==', ['get', 'gruppe_nw'], g]) as unknown as ExpressionSpecification);
      } else zeichnen(['in', v.slice(2), ['coalesce', ['get', 'nutzungen'], '']] as unknown as ExpressionSpecification);
    }));
    const hinweis = document.createElement('p'); hinweis.className = 'klein';
    hinweis.textContent = 'Gebäude anklicken: Adresse, Nutzungen, Haushalte und (mit lokalem Server) Tagesabläufe der Bewohner.';
    k.steuerung.appendChild(hinweis);
    k.legende.innerHTML = `<div><b>Nutzung der Gebäude</b> (3D): Nichtwohnnutzung unten, Wohnanteil darüber</div>
      <div class="leg-reihe">${Object.entries(gr).map(([, v]) => `<span><i style="background:${v.farbe}"></i>${esc(v.titel)}</span>`).join('')}</div>
      <div class="leg-notiz">Nutzungen aus den Betrieben im Gebäude (OSM und synthetisch) und der Wohnungsschätzung; Gebäude auf Schul- und Klinikgelände wie die Einrichtung.</div>`;
    zeichnen();
  },
  aus(k) { entfernen(k.karte, 'ans-geb'); },
};
