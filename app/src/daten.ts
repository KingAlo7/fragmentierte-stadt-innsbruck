// Zugriff auf die Stadtmodelle (staedte/<id>/modell/, Schema 3). Alle Pfade relativ: gleich für lokalen Server und GitHub Pages.

export const SCHEMA = 3;

export interface Ebene { id: string; datei: string; art: string; titel: string; quelle?: string; stufe?: string; layer?: string; anzahl?: number }
export interface GueteZeile { ebene: string; quelle: string; stufe: string; guete: string }
export interface ModellMeta {
  schema: number; id: string; name: string; kernstadt: string; land: string;
  bbox: [number, number, number, number]; mitte: [number, number]; epsg?: number;
  erstellt: string; commit: string; ebenen: Ebene[]; guete: GueteZeile[]; kennzahlen: Record<string, number>;
}
export interface StadtEintrag { id: string; name: string; land: string; mitte: [number, number] }

export const modellPfad = (stadt: string, datei = '') => `staedte/${stadt}/modell/${datei}`;
export const absolut = (pfad: string) => new URL(pfad, document.baseURI).href;

async function json<T>(pfad: string): Promise<T> {
  const r = await fetch(pfad);
  if (!r.ok) throw new Error(`${pfad}: ${r.status}`);
  return r.json() as Promise<T>;
}

export const staedte = () => json<StadtEintrag[]>('staedte/index.json');

export async function modell(stadt: string): Promise<ModellMeta> {
  const m = await json<ModellMeta>(modellPfad(stadt, 'modell.json'));
  if (m.schema !== SCHEMA) throw new Error(`Stadtmodell ${stadt} hat Schema ${m.schema}, die App versteht ${SCHEMA}`);
  return m;
}

export const ebene = (m: ModellMeta, id: string) => m.ebenen.find((e) => e.id === id);
export const laden = <T>(m: ModellMeta, datei: string) => json<T>(modellPfad(m.id, datei));

/** Läuft ein stadtsim-server (Live-Simulation), oder ist das eine statische Veröffentlichung? */
let serverStatus: Promise<boolean> | null = null;
export function serverDa(): Promise<boolean> {
  serverStatus ??= (async () => {
    try { const r = await fetch('api/status', { signal: AbortSignal.timeout(1500) }); return r.ok && (await r.json()).schema === SCHEMA; }
    catch { return false; }
  })();
  return serverStatus;
}

export interface PersonInfo { id: number; alter: number; geschlecht: number; rolle: string }
export interface HaushaltInfo { id: number; typ: string; groesse: number; personen: PersonInfo[] }
/** Haushalte und Personen eines Gebäudes (nur mit lokalem Server). */
export async function gebaeudeDetail(stadt: string, id: number): Promise<HaushaltInfo[] | null> {
  if (!(await serverDa())) return null;
  const r = await fetch(`api/gebaeude/${encodeURIComponent(stadt)}/${id}`);
  return r.ok ? ((await r.json()).haushalte as HaushaltInfo[]) : null;
}
