import type { MapLayerMouseEvent } from 'maplibre-gl';
import { KAT, HAUPT, BAUFORM } from '../farben';
import { modellPfad, absolut } from '../daten';
import { type Ansicht, type Kontext, quelle, entfernen, unterBeschriftung, legendeKategorien, esc } from './basis';

const farbe = (keys: string[]) => ['match', ['get', 'cat'], ...keys.flatMap((k) => [k, KAT[k].farbe]), '#999'] as unknown as string;

function inselInfo(k: Kontext, p: Record<string, unknown>) {
  const json = (s: unknown) => { try { return JSON.parse(String(s)); } catch { return null; } };
  const mix = json(p.mix) as Record<string, number> | null, bf = json(p.bf) as Record<string, number> | null;
  const strassen = json(p.strassen) as string[] | null;
  const balken = (o: Record<string, number> | null) => o && Object.keys(o).length
    ? '<div class="balken">' + Object.entries(o).map(([c, v]) => `<div><span>${esc(KAT[c]?.titel ?? c)}</span><b style="width:${Math.round(v * 100)}%;background:${KAT[c]?.farbe ?? '#999'}"></b><em>${Math.round(v * 100)} %</em></div>`).join('') + '</div>'
    : '';
  k.inspektor(String(p.name), `
    <p class="lage">${esc(p.lage)} · ${esc(p.ha)} ha</p>
    <p>${esc(p.text)}</p>
    ${p.modell ? `<p class="modell"><b>Im Modell:</b> ${esc(p.modell)}</p>` : ''}
    ${bf && Object.keys(bf).length ? '<h4>Bauform (Geschoßfläche)</h4>' + balken(bf) : ''}
    ${mix && Object.keys(mix).length ? '<h4>Dichte je Kategorie</h4>' + balken(mix) : ''}
    ${strassen?.length ? `<p class="klein">Straßen: ${esc(strassen.join(', '))}</p>` : ''}`);
}

function inselAnsicht(id: string, titel: string, datei: string, keys: string[], ebene: string): Ansicht {
  const P = `ans-${id}`;
  return {
    id, titel, ebenen: [ebene],
    verfuegbar: (m) => m.ebenen.some((e) => e.id === ebene),
    async an(k) {
      quelle(k.karte, P, { type: 'geojson', data: absolut(modellPfad(k.m.id, datei)) });
      const vor = unterBeschriftung(k.karte);
      k.karte.addLayer({ id: `${P}-flaeche`, type: 'fill', source: P, paint: { 'fill-color': farbe(keys), 'fill-opacity': 0.55 } }, vor);
      k.karte.addLayer({ id: `${P}-rand`, type: 'line', source: P, paint: { 'line-color': farbe(keys), 'line-width': 1 } }, vor);
      const klick = (e: MapLayerMouseEvent) => { const f = e.features?.[0]; if (f) inselInfo(k, f.properties as Record<string, unknown>); };
      k.karte.on('click', `${P}-flaeche`, klick);
      k.karte.on('mouseenter', `${P}-flaeche`, () => (k.karte.getCanvas().style.cursor = 'pointer'));
      k.karte.on('mouseleave', `${P}-flaeche`, () => (k.karte.getCanvas().style.cursor = ''));
      legendeKategorien(k.legende, keys.map((c) => [KAT[c].farbe, KAT[c].titel]), 'Klick auf eine Fläche zeigt Name, Beschreibung und Kennzahlen.');
    },
    aus(k) { entfernen(k.karte, P); },
  };
}

export const inseln = inselAnsicht('inseln', 'Inseln', 'inseln.geojson', HAUPT, 'inseln');
export const wohnen = inselAnsicht('wohnen', 'Wohnen im Detail', 'wohnen.geojson', BAUFORM, 'wohnen');
