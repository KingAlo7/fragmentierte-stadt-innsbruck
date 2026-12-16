import type { MapLayerMouseEvent } from 'maplibre-gl';
import { laden, type ModellMeta } from '../daten';
import { type Ansicht, quelle, entfernen, unterBeschriftung, knoepfe, esc } from './basis';

interface Kante { g: number[]; k: number; n: string; r: string; f: number[] | null; b: number[] | null }
interface Netz { edges: Kante[]; prof: Record<string, number[][]>; meta: { r2: number | null; mape: number | null; n: number; kalibriert?: boolean } }
interface Zaehlstelle { id: string; name: string; road: string; jdtv: number; pos: [number, number]; est: boolean }

const KLASSE = ['Wohnstraße (Begegnungszone)', 'Wohnstraße', 'Gemeindestraße', 'Landes-/Gemeindestraße', 'Landesstraße', 'Bundesstraße', 'Schnellstraße / Auffahrt', 'Autobahn'];
// eigener Farbton (warm) für Verkehrsmengen, hell = wenig
const RAMPE = ['interpolate', ['linear'], ['coalesce', ['feature-state', 'v'], 0], 0, '#fde2c4', 150, '#f9b673', 600, '#ef7a2d', 1500, '#c4430f', 3000, '#6e1f05'];
const BREITE = ['interpolate', ['linear'], ['coalesce', ['feature-state', 'v'], 0], 0, 0.4, 150, 1.2, 600, 2.6, 1500, 4.5, 3000, 7.5];

function proStunde(comp: number[] | null, prof: number[][], h: number) {
  if (!comp) return 0;
  let v = 0; for (let c = 0; c < 4; c++) v += comp[c] * prof[c][h]; return v;
}

export function geometrie(e: Kante): [number, number][] {
  const out: [number, number][] = []; let a = 0, b = 0;
  for (let j = 0; j < e.g.length; j += 2) { a += e.g[j]; b += e.g[j + 1]; out.push([b / 1e5, a / 1e5]); }
  return out;
}

const gueteText = (m: Netz['meta']) => m.r2 != null
  ? `an ${m.n} Zählwerten kalibriert: R² ${String(m.r2).replace('.', ',')}, mittlere Abweichung ${String(m.mape).replace('.', ',')} %`
  : 'nicht kalibriert (keine Zählstellen); Faktoren aus der Referenzstadt übertragen, nur Größenordnung';

export const verkehr: Ansicht = {
  id: 'verkehr', titel: 'Verkehr (Phase 2)', ebenen: ['verkehr'],
  verfuegbar: (m: ModellMeta) => m.ebenen.some((e) => e.id === 'verkehr'),
  async an(k) {
    const netz = await laden<Netz>(k.m, 'netz.json');
    const feats = netz.edges.map((e, i) => ({ type: 'Feature' as const, id: i, geometry: { type: 'LineString' as const, coordinates: geometrie(e) }, properties: { i } }));
    quelle(k.karte, 'ans-vk', { type: 'geojson', data: { type: 'FeatureCollection', features: feats } });
    const vor = unterBeschriftung(k.karte);
    k.karte.addLayer({ id: 'ans-vk-linie', type: 'line', source: 'ans-vk', layout: { 'line-cap': 'round' },
      paint: { 'line-color': RAMPE as never, 'line-width': BREITE as never } }, vor);
    let tag = 'werktag', stunde = 8, spielt: number | null = null;
    const anzeige = document.createElement('div'); anzeige.className = 'zeit';
    const regler = document.createElement('input'); regler.type = 'range'; regler.min = '0'; regler.max = '23'; regler.value = String(stunde);
    const setzen = () => {
      const P = netz.prof[tag];
      netz.edges.forEach((e, i) => k.karte.setFeatureState({ source: 'ans-vk', id: i }, { v: proStunde(e.f, P, stunde) + proStunde(e.b, P, stunde) }));
      anzeige.textContent = `${tag === 'werktag' ? 'Werktag' : 'Wochenende'}, ${String(stunde).padStart(2, '0')}–${String((stunde + 1) % 24).padStart(2, '0')} Uhr`;
      regler.value = String(stunde);
    };
    regler.oninput = () => { stunde = +regler.value; setzen(); };
    const play = document.createElement('button'); play.type = 'button'; play.className = 'play'; play.textContent = '▶ Tagesablauf';
    play.onclick = () => {
      if (spielt) { clearInterval(spielt); spielt = null; play.textContent = '▶ Tagesablauf'; return; }
      play.textContent = '❚❚ Anhalten'; spielt = window.setInterval(() => { stunde = (stunde + 1) % 24; setzen(); }, 700);
    };
    (verkehr as { _stopp?: () => void })._stopp = () => { if (spielt) clearInterval(spielt); };
    k.steuerung.append(knoepfe([['werktag', 'Werktag'], ['wochenende', 'Wochenende']], tag, (v) => { tag = v; setzen(); }), anzeige, regler, play);
    k.karte.on('click', 'ans-vk-linie', (ev: MapLayerMouseEvent) => {
      const i = ev.features?.[0]?.properties?.i as number; const e = netz.edges[i]; if (!e) return;
      const tagSumme = (c: number[] | null) => c ? Math.round(netz.prof[tag].reduce((s, p, ci) => s + c[ci] * p.reduce((a, b) => a + b, 0), 0)) : null;
      const vf = tagSumme(e.f), vb = tagSumme(e.b);
      k.inspektor(e.n || e.r || KLASSE[e.k], `<p class="lage">${esc(KLASSE[e.k])}${e.r && e.n ? ' · ' + esc(e.r) : ''}</p>
        <p>Kfz pro Tag (${tag === 'werktag' ? 'Werktag' : 'Wochenende'}): <b>${(vf ?? 0) + (vb ?? 0)}</b>${vf != null && vb != null ? ` (${vf} / ${vb} je Richtung)` : ''}</p>
        <p class="klein">Modell: ${esc(gueteText(netz.meta))}</p>`);
    });
    setzen();
    // Zählstellen
    if (k.m.ebenen.some((x) => x.id === 'zaehlstellen')) {
      const zs = await laden<Zaehlstelle[]>(k.m, 'zaehlstellen.json');
      quelle(k.karte, 'ans-vk-zs', { type: 'geojson', data: { type: 'FeatureCollection', features: zs.map((z) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [z.pos[1], z.pos[0]] }, properties: { ...z, pos: '' } })) } });
      k.karte.addLayer({ id: 'ans-vk-zs', type: 'circle', source: 'ans-vk-zs', paint: { 'circle-radius': 6, 'circle-color': '#fff', 'circle-stroke-color': '#22262b', 'circle-stroke-width': 2.5 } });
      k.karte.on('click', 'ans-vk-zs', (ev: MapLayerMouseEvent) => {
        const p = ev.features?.[0]?.properties as unknown as Zaehlstelle; if (!p) return;
        k.inspektor(p.name, `<p class="lage">${esc(p.road)}</p><p>Gemessen: <b>${p.jdtv}</b> Kfz/Tag (Jahresmittel)${String(p.est) === 'true' ? '; Tagesgang geschätzt' : ''}</p>`);
      });
    }
    k.legende.innerHTML = `<div class="rampe" style="background:linear-gradient(90deg,#fde2c4,#f9b673,#ef7a2d,#c4430f,#6e1f05)"></div>
      <div class="rampe-text"><span>0</span><span>600</span><span>1500</span><span>3000+ Kfz/h</span></div>
      <div class="leg-notiz">Beide Richtungen zusammen. ${esc(gueteText(netz.meta))}. ${k.m.ebenen.some((x) => x.id === 'zaehlstellen') ? 'Weiße Punkte: Zählstellen.' : ''}</div>`;
  },
  aus(k) { (verkehr as { _stopp?: () => void })._stopp?.(); entfernen(k.karte, 'ans-vk'); },
};
