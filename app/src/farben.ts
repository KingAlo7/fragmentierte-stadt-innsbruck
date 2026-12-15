// Kategorien und Farben (aus der bisherigen Karte übernommen, damit die Ansichten wiedererkennbar bleiben).

export const KAT: Record<string, { titel: string; farbe: string }> = {
  konsum: { titel: 'Konsum', farbe: '#e8892b' },
  gewerbe: { titel: 'Gewerbe & Produktion', farbe: '#7d55b3' },
  wohnen: { titel: 'Wohnen', farbe: '#d4ad2f' },
  gehoben: { titel: 'Einfamilienhäuser', farbe: '#f4b400' },
  gemischt: { titel: 'Mehrfamilienhäuser', farbe: '#e03c7a' },
  gross: { titel: 'Großwohnanlagen', farbe: '#2a6fdb' },
  bildung: { titel: 'Bildung & Wissen', farbe: '#2f72c4' },
  erholung: { titel: 'Erholung & Freizeit', farbe: '#3fae8c' },
  barriere: { titel: 'Barrieren', farbe: '#3d4249' },
};
export const HAUPT = ['konsum', 'gewerbe', 'wohnen', 'bildung', 'erholung', 'barriere'];
export const BAUFORM = ['gehoben', 'gemischt', 'gross'];

export const WIDMUNG: Record<string, [string, string]> = {
  gewerbe: ['Gewerbe- und Industriegebiet', '#6a3fa0'], betrieb: ['Sonderfläche Betrieb/Lager', '#9b7fc7'],
  handel: ['Einkaufszentrum / Handelsbetrieb', '#e8892b'], kern: ['Kerngebiet', '#b0472f'], misch: ['Allgemeines Mischgebiet', '#c99a6b'],
  wohnmisch: ['Gemischtes Wohngebiet', '#8fae8c'], wohn: ['Wohngebiet', '#bcd8b0'], gefwohn: ['Vorbehalt geförderter Wohnbau', '#d1453b'],
  dorf: ['Landwirtschaftliches Mischgebiet', '#d8cf9a'], bildung: ['Sonderfläche Bildung', '#2f72c4'], freizeit: ['Sonderfläche Grün/Sport/Freizeit', '#3fae8c'],
  gast: ['Sonderfläche Beherbergung/Gastronomie', '#f2b880'], sonder: ['Sonstige Sonder-/Vorbehaltsfläche', '#b9bcc0'], sonst: ['Sonstiges', '#d0d0d0'],
};

/** Stufe der Herkunft (Plan, Abschnitt 4): A amtlich/lokal, B national, C global, L Literaturmodell, S Spielmechanik */
export const STUFE: Record<string, string> = {
  A: 'amtlich/lokal gemessen', B: 'national (Statistik)', C: 'global (OSM, Overture …)', L: 'Modell aus der Literatur', S: 'Spielmechanik',
};

/** Fortlaufende Farbskala (ein Farbton, hell = wenig/schnell). Fünf Stufen, auf sichtbare Abstände geprüft. */
export const BLAU5 = ['#84b9f3', '#519ced', '#257de0', '#1b64be', '#0e3d7e'];
export const UNERREICHT = '#c9c9c9';
