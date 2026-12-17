// Ansicht Verkehrsfluss: Ergebnis der Verkehrssimulation (Phase D3/D4). Belastung oder Stau je Stunde auf dem Netz,
// Partikel = echte simulierte Fahrten (Stichprobe) auf ihren Routen, Zählstellen gezählt gegen simuliert.
import maplibregl, { type MapLayerMouseEvent, type CustomLayerInterface } from 'maplibre-gl';
import { modellPfad, type ModellMeta } from '../daten';
import { type Ansicht, quelle, entfernen, unterBeschriftung, knoepfe, esc } from './basis';

// ---------------------------------------------------------------------------------------------------------------------
// Datei verkehr.bin.gz lesen (Format: stadtsim/verkehrsfluss.py)
interface Zaehlstelle {
  id: string; name: string; road: string; pos: [number, number] | null; kordon: boolean; gezaehlt: number; simuliert: number;
  strecken: number[]; gezaehlt_h: number[] | null; simuliert_h: number[]; simuliert_quer: number; gezaehlt_lkw?: number; simuliert_lkw?: number;
}
interface Kopf {
  n: number; m: number; anteil: number; klassen: string[]; namen: string[]; arten: string[]; abschnitte: [string, string, number][];
  zaehlstellen: Zaehlstelle[]; pruefung: { pruefstellen: number; r2: number | null; korrelation: number | null; mittlere_abweichung: number | null;
    summe_simuliert_zu_gezaehlt: number | null; hinweis?: string;
    lkw?: { pruefstellen: number; korrelation: number | null; summe_simuliert_zu_gezaehlt: number | null } };
  simulation: { angekommen: number; fahrzeug_km: number; fahrzeug_h: number; v_mittel_kmh: number }; fahrten_je_art: Record<string, number>;
}
type Feld = Float32Array | Uint32Array | Int32Array | Uint16Array | Uint8Array;
interface Daten { kopf: Kopf; f: Record<string, Feld> }

const TYPEN: Record<string, (b: ArrayBuffer, o: number, n: number) => Feld> = {
  f4: (b, o, n) => new Float32Array(b, o, n), u4: (b, o, n) => new Uint32Array(b, o, n), i4: (b, o, n) => new Int32Array(b, o, n),
  u2: (b, o, n) => new Uint16Array(b, o, n), u1: (b, o, n) => new Uint8Array(b, o, n),
};
const GROESSE: Record<string, number> = { f4: 4, u4: 4, i4: 4, u2: 2, u1: 1 };

const cache = new Map<string, Promise<Daten>>();
export function verkehrLaden(m: ModellMeta): Promise<Daten> {
  if (!cache.has(m.id)) cache.set(m.id, (async () => {
    const r = await fetch(modellPfad(m.id, 'verkehr.bin.gz'));
    if (!r.ok) throw new Error(`verkehr.bin.gz: ${r.status}`);
    let buf = await r.arrayBuffer();
    const magie = new TextDecoder().decode(new Uint8Array(buf, 0, 4));
    if (magie !== 'SSV1') buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    const dv = new DataView(buf); const kl = dv.getUint32(4, true);
    const kopf = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, kl))) as Kopf;
    let o = 8 + kl; o += (4 - (o % 4)) % 4;
    const f: Record<string, Feld> = {};
    for (const [name, typ, n] of kopf.abschnitte) {
      f[name] = TYPEN[typ](buf, o, n); o += n * GROESSE[typ]; o += (4 - (o % 4)) % 4;
    }
    return { kopf, f };
  })());
  return cache.get(m.id)!;
}

// ---------------------------------------------------------------------------------------------------------------------
// Farben: Partikel als drei Gruppen (erste drei Plätze der geprüften Palette; mehr Farben sind bei Punkten nicht trennbar)
const GRUPPEN: { titel: string; farbe: [number, number, number]; arten: string[] }[] = [
  { titel: 'Bewohner und Pendler', farbe: [0x25, 0x7d, 0xe0], arten: ['binnen', 'ein', 'aus'] },
  { titel: 'Umland, Gäste, Durchgang', farbe: [0xf4, 0x72, 0x30], arten: ['umland', 'tourist', 'durch'] },
  { titel: 'Wirtschaft, Lkw, Busse', farbe: [0x00, 0xb8, 0x94], arten: ['wirtschaft', 'lkw', 'bus'] },
];
const hex = (c: [number, number, number]) => '#' + c.map((x) => x.toString(16).padStart(2, '0')).join('');
// Belastung und Stau: ein warmer Farbton, hell = wenig (wie die bisherige Verkehrsansicht)
const WARM = ['#fde2c4', '#f9b673', '#ef7a2d', '#c4430f', '#6e1f05'];
const zahl = (x: number) => Math.round(x).toLocaleString('de-AT');
const uhr = (s: number) => `${String(Math.floor(s / 3600) % 24).padStart(2, '0')}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}`;

// ---------------------------------------------------------------------------------------------------------------------
// Partikel: Lage jeder Fahrt der Stichprobe zur Zeit T aus Route und Fahrzeiten je Stunde
class Partikel {
  n: number; mx: Float32Array; my: Float32Array; seglen: Float32Array;   // Punkte der Strecken (Mercator) und Länge bis dahin
  start: Uint32Array; ende: Float32Array; zeiten: Float32Array; gruppe: Uint8Array;
  pos: Float32Array; farbe: Float32Array; aktiv = 0;
  constructor(public d: Daten) {
    const { f, kopf } = d; const geo = f.geo as Float32Array; const off = f.geo_off as Uint32Array;
    const np = geo.length / 2; this.n = kopf.m;
    this.mx = new Float32Array(np); this.my = new Float32Array(np); this.seglen = new Float32Array(np);
    for (let i = 0; i < np; i++) { const c = maplibregl.MercatorCoordinate.fromLngLat([geo[2 * i], geo[2 * i + 1]]); this.mx[i] = c.x; this.my[i] = c.y; }
    for (let l = 0; l < kopf.n; l++) {
      let s = 0; this.seglen[off[l]] = 0;
      for (let p = off[l] + 1; p < off[l + 1]; p++) { s += Math.hypot(this.mx[p] - this.mx[p - 1], this.my[p] - this.my[p - 1]); this.seglen[p] = s; }
    }
    // Eintrittszeiten je Strecke der Route: Fahrzeit der Stunde (simuliert), sonst freie Fahrt
    const fo = f.f_off as Uint32Array, fs = f.f_str, ab = f.f_ab as Uint32Array, t = f.t as Uint16Array, frei = f.frei as Float32Array;
    this.zeiten = new Float32Array(fo[this.n] + this.n); this.start = new Uint32Array(this.n); this.ende = new Float32Array(this.n);
    this.gruppe = new Uint8Array(this.n);
    const artGruppe = kopf.arten.map((a) => Math.max(0, GRUPPEN.findIndex((g) => g.arten.includes(a))));
    let z = 0;
    for (let i = 0; i < this.n; i++) {
      this.start[i] = z; let tt = ab[i];
      for (let k = fo[i]; k < fo[i + 1]; k++) {
        this.zeiten[z++] = tt; const l = fs[k]; const h = Math.floor(tt / 3600) % 24; const th = t[l * 24 + h];
        tt += th > 0 ? th / 10 : frei[l];
      }
      this.zeiten[z++] = tt; this.ende[i] = tt; this.gruppe[i] = artGruppe[(f.f_art as Uint8Array)[i]];
    }
    this.pos = new Float32Array(this.n * 2); this.farbe = new Float32Array(this.n);
  }
  /** Lagen zur Zeit T berechnen; gibt die Zahl aktiver Partikel zurück. */
  rechnen(T: number, sichtbar: boolean[]): number {
    const { f } = this.d; const fo = f.f_off as Uint32Array, fs = f.f_str, ab = f.f_ab as Uint32Array, off = f.geo_off as Uint32Array;
    let a = 0;
    // Fahrten sind nach Abfahrt sortiert: nur die bis T abgefahrenen prüfen
    let hi = this.n; { let lo = 0; while (lo < hi) { const mid = (lo + hi) >> 1; if (ab[mid] <= T) lo = mid + 1; else hi = mid; } }
    for (let i = 0; i < hi; i++) {
      if (this.ende[i] <= T || !sichtbar[this.gruppe[i]]) continue;
      const s = this.start[i], nl = fo[i + 1] - fo[i];
      let lo = 0, h2 = nl - 1;   // Strecke k mit zeiten[s+k] <= T < zeiten[s+k+1]
      while (lo < h2) { const mid = (lo + h2 + 1) >> 1; if (this.zeiten[s + mid] <= T) lo = mid; else h2 = mid - 1; }
      const l = fs[fo[i] + lo]; const t0 = this.zeiten[s + lo], t1 = this.zeiten[s + lo + 1];
      const anteil = t1 > t0 ? (T - t0) / (t1 - t0) : 0;
      const p0 = off[l], p1 = off[l + 1] - 1; const ziel = anteil * this.seglen[p1];
      let p = p0 + 1; while (p < p1 && this.seglen[p] < ziel) p++;
      const sl = this.seglen[p] - this.seglen[p - 1]; const u = sl > 0 ? (ziel - this.seglen[p - 1]) / sl : 0;
      this.pos[2 * a] = this.mx[p - 1] + u * (this.mx[p] - this.mx[p - 1]); this.pos[2 * a + 1] = this.my[p - 1] + u * (this.my[p] - this.my[p - 1]);
      this.farbe[a] = this.gruppe[i]; a++;
    }
    this.aktiv = a; return a;
  }
}

/** WebGL-Ebene für die Partikel (eigene Ebene von MapLibre). */
function partikelEbene(pt: Partikel): CustomLayerInterface {
  let prog: WebGLProgram, bPos: WebGLBuffer, bFarbe: WebGLBuffer;
  const vs = `attribute vec2 a_pos; attribute float a_g; uniform mat4 u_m; uniform float u_r; varying float v_g;
    void main() { gl_Position = u_m * vec4(a_pos, 0.0, 1.0); gl_PointSize = u_r; v_g = a_g; }`;
  const fsrc = `precision mediump float; varying float v_g; uniform vec3 u_c[3];
    void main() { vec2 d = gl_PointCoord - 0.5; float r = length(d); if (r > 0.5) discard;
      vec3 c = v_g < 0.5 ? u_c[0] : (v_g < 1.5 ? u_c[1] : u_c[2]);
      float rand = smoothstep(0.40, 0.44, r); gl_FragColor = vec4(mix(c, vec3(1.0), rand), 1.0); }`;
  return {
    id: 'ans-vf-partikel', type: 'custom', renderingMode: '2d',
    onAdd(_map, gl) {
      const sh = (typ: number, src: string) => { const s = gl.createShader(typ)!; gl.shaderSource(s, src); gl.compileShader(s); return s; };
      prog = gl.createProgram()!; gl.attachShader(prog, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, fsrc)); gl.linkProgram(prog);
      bPos = gl.createBuffer()!; bFarbe = gl.createBuffer()!;
    },
    render(gl, args) {
      if (!pt.aktiv) return;
      gl.useProgram(prog);
      const m = (args as unknown as { defaultProjectionData?: { mainMatrix: Float32Array }; modelViewProjectionMatrix?: Float32Array });
      gl.uniformMatrix4fv(gl.getUniformLocation(prog, 'u_m'), false, m.defaultProjectionData?.mainMatrix ?? (args as unknown as Float32Array));
      const zoom = (this as unknown as { _z?: number })._z ?? 12;
      gl.uniform1f(gl.getUniformLocation(prog, 'u_r'), Math.max(4, Math.min(12, (zoom - 9) * 2)) * devicePixelRatio);
      gl.uniform3fv(gl.getUniformLocation(prog, 'u_c[0]'), GRUPPEN.flatMap((g) => g.farbe.map((x) => x / 255)));
      gl.bindBuffer(gl.ARRAY_BUFFER, bPos); gl.bufferData(gl.ARRAY_BUFFER, pt.pos.subarray(0, 2 * pt.aktiv), gl.DYNAMIC_DRAW);
      const lp = gl.getAttribLocation(prog, 'a_pos'); gl.enableVertexAttribArray(lp); gl.vertexAttribPointer(lp, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, bFarbe); gl.bufferData(gl.ARRAY_BUFFER, pt.farbe.subarray(0, pt.aktiv), gl.DYNAMIC_DRAW);
      const lg = gl.getAttribLocation(prog, 'a_g'); gl.enableVertexAttribArray(lg); gl.vertexAttribPointer(lg, 1, gl.FLOAT, false, 0, 0);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.drawArrays(gl.POINTS, 0, pt.aktiv);
    },
  };
}

// ---------------------------------------------------------------------------------------------------------------------
/** Tagesgang gezählt gegen simuliert (24 Stunden) als kleines Liniendiagramm mit Hover je Stunde. */
export function tagesgang(gez: number[] | null, sim: number[]): string {
  const B = 300, H = 120, l = 34, r = 8, o = 10, u = 22;
  const max = Math.max(1, ...sim, ...(gez ?? [])); const sk = niceMax(max);
  const x = (h: number) => l + (h + 0.5) * (B - l - r) / 24, y = (v: number) => o + (H - o - u) * (1 - v / sk);
  const linie = (w: number[], farbe: string) => `<polyline fill="none" stroke="${farbe}" stroke-width="2" stroke-linejoin="round" points="${w.map((v, h) => `${x(h).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}"/>`;
  let s = `<svg viewBox="0 0 ${B} ${H}" width="100%" role="img" aria-label="Tagesgang gezählt und simuliert">`;
  for (const v of [0, sk / 2, sk]) s += `<line x1="${l}" x2="${B - r}" y1="${y(v)}" y2="${y(v)}" stroke="#e4e4e4"/><text x="${l - 4}" y="${y(v) + 3}" font-size="8" text-anchor="end" fill="#666">${zahl(v)}</text>`;
  for (const h of [0, 6, 12, 18]) s += `<text x="${x(h)}" y="${H - 8}" font-size="8" text-anchor="middle" fill="#666">${h} Uhr</text>`;
  if (gez) s += linie(gez, '#257de0');
  s += linie(sim, '#f47230');
  for (let h = 0; h < 24; h++) s += `<rect x="${x(h) - (B - l - r) / 48}" y="${o}" width="${(B - l - r) / 24}" height="${H - o - u}" fill="transparent"><title>${h}–${h + 1} Uhr: ${gez ? `gezählt ${zahl(gez[h])}, ` : ''}simuliert ${zahl(sim[h])} Kfz/h</title></rect>`;
  return s + '</svg>';
}
function niceMax(v: number) { const p = 10 ** Math.floor(Math.log10(v)); for (const k of [1, 2, 2.5, 5, 10]) if (k * p >= v) return k * p; return 10 * p; }

// ---------------------------------------------------------------------------------------------------------------------
let stopp: (() => void) | null = null;

export const verkehrsfluss: Ansicht = {
  id: 'verkehrsfluss', titel: 'Verkehrsfluss', ebenen: ['verkehrsfluss'],
  verfuegbar: (m: ModellMeta) => m.ebenen.some((e) => e.id === 'verkehrsfluss'),
  async an(k) {
    k.legende.innerHTML = '<div class="leg-notiz">Verkehrssimulation wird geladen …</div>';
    const d = await verkehrLaden(k.m); const { kopf, f } = d;
    const geo = f.geo as Float32Array, off = f.geo_off as Uint32Array, gegen = f.gegen as Int32Array, b = f.b as Uint16Array, t = f.t as Uint16Array, frei = f.frei as Float32Array;
    // Linien: je Straßenabschnitt eine (beide Richtungen zusammen)
    const feats: { type: 'Feature'; id: number; geometry: { type: 'LineString'; coordinates: [number, number][] }; properties: { i: number } }[] = [];
    for (let i = 0; i < kopf.n; i++) {
      if (gegen[i] >= 0 && gegen[i] < i) continue;
      const c: [number, number][] = []; for (let p = off[i]; p < off[i + 1]; p++) c.push([geo[2 * p], geo[2 * p + 1]]);
      feats.push({ type: 'Feature' as const, id: i, geometry: { type: 'LineString' as const, coordinates: c }, properties: { i } });
    }
    quelle(k.karte, 'ans-vf', { type: 'geojson', data: { type: 'FeatureCollection', features: feats } });
    const vor = unterBeschriftung(k.karte);
    let modus = 'belastung';
    const farbe = () => (modus === 'belastung'
      ? ['interpolate', ['linear'], ['coalesce', ['feature-state', 'v'], 0], 0, WARM[0], 150, WARM[1], 600, WARM[2], 1500, WARM[3], 3000, WARM[4]]
      : ['interpolate', ['linear'], ['coalesce', ['feature-state', 'v'], 1], 1, WARM[0], 1.3, WARM[1], 2, WARM[2], 3, WARM[3], 5, WARM[4]]);
    const breite = ['interpolate', ['linear'], ['coalesce', ['feature-state', 'q'], 0], 0, 0.4, 150, 1.2, 600, 2.4, 1500, 4.2, 3000, 7];
    k.karte.addLayer({ id: 'ans-vf-linie', type: 'line', source: 'ans-vf', layout: { 'line-cap': 'round' },
      paint: { 'line-color': farbe() as never, 'line-width': breite as never, 'line-opacity': 0.85 } }, vor);

    let T = 7.5 * 3600, tempo = 120, spielt = false, letzteStunde = -1, letzt = 0, rahmen = 0;
    const sichtbar = [true, true, true];
    const stundeSetzen = (h: number) => {
      for (const ft of feats) {
        const i = ft.id; const g = gegen[i]; const q = b[i * 24 + h] + (g >= 0 ? b[g * 24 + h] : 0);
        const v = (l: number) => (t[l * 24 + h] > 0 ? t[l * 24 + h] / 10 / frei[l] : 1);
        k.karte.setFeatureState({ source: 'ans-vf', id: i }, { q, v: modus === 'belastung' ? q : Math.max(v(i), g >= 0 ? v(g) : 1) });
      }
    };
    // Partikel
    const pt = kopf.m ? new Partikel(d) : null;
    const ebene = pt ? partikelEbene(pt) : null;
    if (ebene) k.karte.addLayer(ebene);
    const anzeige = document.createElement('div'); anzeige.className = 'zeit';
    const regler = document.createElement('input'); regler.type = 'range'; regler.min = '0'; regler.max = String(24 * 60 - 1); regler.step = '1';
    const zeichnen = () => {
      const h = Math.floor(T / 3600) % 24;
      if (h !== letzteStunde) { letzteStunde = h; stundeSetzen(h); }
      const n = pt ? pt.rechnen(T, sichtbar) : 0;
      if (ebene) (ebene as unknown as { _z: number })._z = k.karte.getZoom();
      anzeige.textContent = `Werktag ${uhr(T)} Uhr${pt ? ` · ${zahl(n / kopf.anteil)} Kfz unterwegs` : ''}`;
      regler.value = String(Math.floor(T / 60));
      k.karte.triggerRepaint();
    };
    regler.oninput = () => { T = +regler.value * 60; zeichnen(); };
    const play = document.createElement('button'); play.type = 'button'; play.className = 'play'; play.textContent = '▶ Abspielen';
    const schleife = (zeit: number) => {
      if (!spielt) return;
      const dt = letzt ? Math.min(0.1, (zeit - letzt) / 1000) : 0; letzt = zeit;
      T = (T + dt * tempo) % 86400; zeichnen(); rahmen = requestAnimationFrame(schleife);
    };
    play.onclick = () => {
      spielt = !spielt; play.textContent = spielt ? '❚❚ Anhalten' : '▶ Abspielen';
      if (spielt) { letzt = 0; rahmen = requestAnimationFrame(schleife); } else cancelAnimationFrame(rahmen);
    };
    stopp = () => { spielt = false; cancelAnimationFrame(rahmen); };
    k.steuerung.append(
      knoepfe([['belastung', 'Belastung'], ['stau', 'Stau']], modus, (v) => {
        modus = v; k.karte.setPaintProperty('ans-vf-linie', 'line-color', farbe() as never); letzteStunde = -1; zeichnen(); legende();
      }),
      anzeige, regler, play,
      knoepfe([['60', '1 min/s'], ['120', '2 min/s'], ['600', '10 min/s']], String(tempo), (v) => { tempo = +v; }),
    );
    // Filter der Partikelgruppen
    if (pt) {
      const fl = document.createElement('div'); fl.className = 'leg-reihe';
      GRUPPEN.forEach((g, gi) => {
        const n = g.arten.reduce((s, a) => s + (kopf.fahrten_je_art[a] ?? 0), 0);
        const lab = document.createElement('label'); lab.className = 'schalter';
        lab.innerHTML = `<input type="checkbox" checked><span><i style="background:${hex(g.farbe)}"></i>${esc(g.titel)} (${zahl(n)})</span>`;
        lab.querySelector('input')!.onchange = (e) => { sichtbar[gi] = (e.target as HTMLInputElement).checked; zeichnen(); };
        fl.appendChild(lab);
      });
      k.steuerung.appendChild(fl);
    }
    // Prüfung an Zählstellen
    const pr = kopf.pruefung; const info = document.createElement('div'); info.className = 'klein';
    info.innerHTML = `${zahl(kopf.simulation.angekommen)} Kfz-Fahrten, ${zahl(kopf.simulation.fahrzeug_km)} Fz-km, Ø ${String(kopf.simulation.v_mittel_kmh).replace('.', ',')} km/h.`
      + (pr.pruefstellen ? ` Prüfung ohne Anpassung an ${pr.pruefstellen} Zählstellen (Pkw): R² ${String(pr.r2).replace('.', ',')}, mittlere Abweichung ${Math.round(100 * (pr.mittlere_abweichung ?? 0))} %, Summe simuliert/gezählt ${String(pr.summe_simuliert_zu_gezaehlt).replace('.', ',')}.` : ' Keine Zählstellen zur Prüfung.')
      + (pr.lkw?.pruefstellen ? ` Lkw: Korrelation ${String(pr.lkw.korrelation).replace('.', ',')}, Summe simuliert/gezählt ${String(pr.lkw.summe_simuliert_zu_gezaehlt).replace('.', ',')}.` : '');
    k.steuerung.appendChild(info);

    // Klick auf eine Strecke
    k.karte.on('click', 'ans-vf-linie', (ev: MapLayerMouseEvent) => {
      const i = ev.features?.[0]?.properties?.i as number; if (i == null) return;
      const g = gegen[i]; const [name, ref] = kopf.namen[(f.name as Uint32Array)[i]].split('|');
      const gang = Array.from({ length: 24 }, (_, h) => b[i * 24 + h] + (g >= 0 ? b[g * 24 + h] : 0));
      const tag = gang.reduce((s, x) => s + x, 0); const h = Math.floor(T / 3600) % 24;
      const v = (l: number) => (t[l * 24 + h] > 0 ? t[l * 24 + h] / 10 / frei[l] : 1);
      k.inspektor(name || ref || kopf.klassen[(f.klasse as Uint8Array)[i]], `<p class="lage">${esc(kopf.klassen[(f.klasse as Uint8Array)[i]])}${ref && name ? ' · ' + esc(ref) : ''}</p>
        <table class="tab"><tr><td>Kfz pro Werktag</td><td><b>${zahl(tag)}</b>${g >= 0 ? ` (${zahl(gang.reduce((s, _x, hh) => s + b[i * 24 + hh], 0))} / ${zahl(gang.reduce((s, _x, hh) => s + b[g * 24 + hh], 0))})` : ''}</td></tr>
        <tr><td>${h}–${h + 1} Uhr</td><td>${zahl(gang[h])} Kfz/h, Fahrzeit ×${Math.max(v(i), g >= 0 ? v(g) : 1).toLocaleString('de-AT', { maximumFractionDigits: 1 })} der freien Fahrt</td></tr></table>
        <h4>Tagesgang (simuliert)</h4>${tagesgang(null, gang)}
        <p class="klein">Simulation: Warteschlangenmodell im Rust-Kern, Hochrechnung aller Fahrten (Pkw und Lieferwagen).</p>`);
    });
    // Zählstellen
    const zs = kopf.zaehlstellen.filter((z) => z.pos);
    quelle(k.karte, 'ans-vf-zs', { type: 'geojson', data: { type: 'FeatureCollection', features: zs.map((z, j) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [z.pos![1], z.pos![0]] }, properties: { j, k: z.kordon } })) } });
    k.karte.addLayer({ id: 'ans-vf-zs', type: 'circle', source: 'ans-vf-zs', paint: { 'circle-radius': 6.5, 'circle-color': '#fff', 'circle-stroke-color': '#22262b',
      'circle-stroke-width': ['case', ['get', 'k'], 1.5, 2.5] as never } });
    k.karte.on('click', 'ans-vf-zs', (ev: MapLayerMouseEvent) => {
      const z = zs[ev.features?.[0]?.properties?.j as number]; if (!z) return;
      const abw = z.simuliert / z.gezaehlt - 1;
      k.inspektor(z.name, `<p class="lage">${esc(z.road)}</p>
        <table class="tab"><tr><td>gezählt (Pkw, Werktag)</td><td><b>${zahl(z.gezaehlt)}</b></td></tr>
        <tr><td>simuliert</td><td><b>${zahl(z.simuliert)}</b> (${abw >= 0 ? '+' : ''}${Math.round(100 * abw)} %)</td></tr>
        ${z.gezaehlt_lkw ? `<tr><td>über 3,5 t (Lkw, Busse) gezählt / simuliert</td><td>${zahl(z.gezaehlt_lkw)} / ${zahl(z.simuliert_lkw ?? 0)}</td></tr>` : ''}</table>
        ${z.kordon ? '<p class="klein">Kordonstelle: Hier wird der Durchgangsverkehr auf die Zählung ergänzt. Sie ist Randbedingung, keine Prüfung.</p>' : ''}
        <h4>Tagesgang</h4><div class="leg-reihe"><span><i style="background:#257de0"></i>gezählt</span><span><i style="background:#f47230"></i>simuliert</span></div>
        ${tagesgang(z.gezaehlt_h, z.simuliert_h)}
        <p class="klein">Simuliert: Median der Querschnitte entlang des Zählabschnitts (Tagesgang dieses Querschnitts, ${zahl(z.simuliert_quer)} Kfz/Tag). Gezählt: Jahresmittel der Werktage, ohne Lkw.</p>`);
    });
    const legende = () => {
      k.legende.innerHTML = `<div><b>${modus === 'belastung' ? 'Kfz je Stunde' : 'Fahrzeit gegenüber freier Fahrt'}</b></div>
        <div class="rampe" style="background:linear-gradient(90deg,${WARM.join(',')})"></div>
        <div class="rampe-text">${modus === 'belastung' ? '<span>0</span><span>600</span><span>1500</span><span>3000+</span>' : '<span>×1</span><span>×2</span><span>×3</span><span>×5</span>'}</div>
        ${pt ? `<div class="leg-reihe">${GRUPPEN.map((g) => `<span><i style="background:${hex(g.farbe)}"></i>${esc(g.titel)}</span>`).join('')}</div>` : ''}
        <div class="leg-notiz">Punkte: jede ${Math.round(1 / kopf.anteil)}. simulierte Kfz-Fahrt auf ihrer Route (Lkw und Linienbusse in der Gruppe Wirtschaft). Weiße Kreise: Zählstellen (dünn = Kordon).</div>`;
    };
    legende(); zeichnen();
  },
  aus(k) { stopp?.(); stopp = null; entfernen(k.karte, 'ans-vf'); },
};
