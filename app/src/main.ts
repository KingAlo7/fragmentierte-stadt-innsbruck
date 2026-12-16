import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { Protocol } from 'pmtiles';
import './stil.css';
import { staedte, modell, serverDa, type ModellMeta } from './daten';
import { STUFE } from './farben';
import { type Ansicht, type Kontext, esc, entfernen } from './ansichten/basis';
import { inseln, wohnen } from './ansichten/inseln';
import { heatmap } from './ansichten/heatmap';
import { verkehr } from './ansichten/verkehr';
import { verkehrsfluss } from './ansichten/verkehrsfluss';
import { wirtschaft } from './ansichten/wirtschaft';
import { erreichbarkeit } from './ansichten/erreichbarkeit';
import { bevoelkerung } from './ansichten/bevoelkerung';
import { arbeit } from './ansichten/arbeit';
import { OVERLAYS } from './ansichten/ebenen';
import { simPanel } from './sim';

const ANSICHTEN: Ansicht[] = [bevoelkerung, arbeit, wirtschaft, verkehrsfluss, inseln, wohnen, heatmap, verkehr, erreichbarkeit];
const $ = <T extends HTMLElement>(s: string) => document.querySelector(s) as T;

maplibregl.addProtocol('pmtiles', new Protocol().tile);
const karte = new maplibregl.Map({ container: 'karte', style: 'https://tiles.openfreemap.org/styles/positron', center: [11.39, 47.26], zoom: 11.5, maxPitch: 70, attributionControl: { compact: true } });
(window as unknown as { __karte: typeof karte }).__karte = karte;   // für Browser-Tests
karte.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');
karte.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right');

const inspektor = (titel: string, html: string) => {
  const el = $('#inspektor'); el.hidden = false; el.querySelector('div')!.innerHTML = `<h3>${esc(titel)}</h3>${html}`;
};
$('#inspektor-zu').onclick = () => { $('#inspektor').hidden = true; entfernen(karte, 'pers'); };

let m: ModellMeta; let aktiv: Ansicht | null = null; const ovAn = new Set<string>(['grenzen', 'barrieren']);
const ktx = (): Kontext => ({ karte, m, steuerung: $('#steuerung'), legende: $('#legende'), inspektor });

async function ansichtWaehlen(a: Ansicht) {
  if (aktiv) aktiv.aus(ktx());
  $('#steuerung').innerHTML = ''; $('#legende').innerHTML = '';
  aktiv = a;
  document.querySelectorAll('#ansichten button').forEach((b) => b.setAttribute('aria-pressed', String((b as HTMLElement).dataset.id === a.id)));
  await a.an(ktx());
  OVERLAYS.filter((o) => ovAn.has(o.id)).forEach((o) => { o.aus(karte); o.an(karte, m, inspektor); });   // Overlays obenauf
  if (location.hash !== `#${m.id}/${a.id}`) history.replaceState(null, '', `#${m.id}/${a.id}`);
}

function stufe(ebeneId: string) {
  const e = m.ebenen.find((x) => x.id === ebeneId);
  return e?.stufe ? `<span class="stufe s-${esc(e.stufe[0])}" title="${esc(STUFE[e.stufe] ?? '')}: ${esc(e.quelle ?? '')}">${esc(e.stufe)}</span>` : '';
}

async function stadtLaden(id: string, ansicht?: string) {
  m = await modell(id);
  $('#inspektor').hidden = true;
  const [w, s, o, n] = m.bbox;
  karte.fitBounds([[w, s], [o, n]], { padding: 20, duration: 0 });
  document.title = `stadtsim · ${m.name}`;
  // Ansichten
  const av = ANSICHTEN.filter((a) => a.verfuegbar(m));
  $('#ansichten').innerHTML = '';
  for (const a of av) {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.id = a.id; b.innerHTML = esc(a.titel) + stufe(a.ebenen[0]);
    b.onclick = () => ansichtWaehlen(a); $('#ansichten').appendChild(b);
  }
  // Ebenen
  $('#ebenen').innerHTML = '';
  for (const o of OVERLAYS.filter((x) => m.ebenen.some((e) => e.id === x.ebene))) {
    const l = document.createElement('label'); l.className = 'schalter';
    l.innerHTML = `<input type="checkbox" ${ovAn.has(o.id) ? 'checked' : ''}><span>${esc(o.titel)}</span>${stufe(o.ebene)}`;
    l.querySelector('input')!.onchange = (e) => {
      if ((e.target as HTMLInputElement).checked) { ovAn.add(o.id); o.an(karte, m, inspektor); if (o.id === 'gebaeude') karte.easeTo({ pitch: Math.max(karte.getPitch(), 50), ...(karte.getZoom() < 13.5 ? { zoom: 14.5, center: m.mitte } : {}) }); }
      else { ovAn.delete(o.id); o.aus(karte); }
    };
    $('#ebenen').appendChild(l);
  }
  OVERLAYS.forEach((o) => o.aus(karte));
  // Gütetabelle
  $('#guete').innerHTML = '<table class="tab guete">' + m.guete.map((g) => `<tr><td>${esc(g.ebene)}</td><td><span class="stufe s-${esc(g.stufe[0])}" title="${esc(STUFE[g.stufe] ?? '')}">${esc(g.stufe)}</span></td><td>${esc(g.quelle)}<div class="klein">${esc(g.guete)}</div></td></tr>`).join('') + '</table>'
    + `<p class="klein">Stadtmodell Schema ${m.schema}, erstellt ${esc(m.erstellt)} (${esc(m.commit)}). A amtlich · B national · C global · L Literatur · S Spielmechanik</p>`;
  if (!$('#sim').hidden) simPanel($('#sim-inhalt'), m.id);
  await ansichtWaehlen(av.find((a) => a.id === ansicht) ?? av[0]);
}

karte.on('load', async () => {
  const liste = await staedte();
  const sel = $<HTMLSelectElement>('#stadt');
  sel.innerHTML = liste.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const [hs, ha] = location.hash.slice(1).split('/');
  const start = liste.find((s) => s.id === hs)?.id ?? (liste.find((s) => s.id === 'innsbruck') ?? liste[0]).id;
  sel.value = start; sel.onchange = () => stadtLaden(sel.value);
  if (await serverDa()) $('#sim').hidden = false;
  await stadtLaden(start, ha);
  // Links mit #stadt/ansicht (auch Zurück/Vor im Browser)
  window.addEventListener('hashchange', async () => {
    const [s, an] = location.hash.slice(1).split('/');
    if (s && s !== m.id && liste.some((x) => x.id === s)) { sel.value = s; await stadtLaden(s, an); }
    else if (an && an !== aktiv?.id) { const a = ANSICHTEN.find((x) => x.id === an && x.verfuegbar(m)); if (a) await ansichtWaehlen(a); }
  });
});
