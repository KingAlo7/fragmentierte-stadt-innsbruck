import type { Map as Karte, GeoJSONSourceSpecification } from 'maplibre-gl';
import type { ModellMeta } from '../daten';

/** Was eine Ansicht von der App bekommt. */
export interface Kontext {
  karte: Karte;
  m: ModellMeta;
  /** Bedienelemente der Ansicht (unter der Ansichtswahl) */
  steuerung: HTMLElement;
  /** Legende (unten links auf der Karte) */
  legende: HTMLElement;
  /** Inspektor rechts: Inhalt anzeigen (HTML) */
  inspektor: (titel: string, html: string) => void;
}

export interface Ansicht {
  id: string;
  titel: string;
  /** Ebenen des Stadtmodells, aus denen die Ansicht stammt (für die Herkunftsangabe) */
  ebenen: string[];
  verfuegbar: (m: ModellMeta) => boolean;
  an: (k: Kontext) => Promise<void>;
  aus: (k: Kontext) => void;
}

/** Unter die erste Beschriftung der Grundkarte legen, damit Ortsnamen lesbar bleiben. */
export function unterBeschriftung(karte: Karte): string | undefined {
  return karte.getStyle().layers.find((l) => l.type === 'symbol')?.id;
}

export function quelle(karte: Karte, id: string, spec: GeoJSONSourceSpecification) {
  if (karte.getSource(id)) karte.removeSource(id);
  karte.addSource(id, spec);
}

/** Alle Ebenen und Quellen mit diesem Präfix entfernen. */
export function entfernen(karte: Karte, praefix: string) {
  for (const l of [...karte.getStyle().layers].reverse()) if (l.id.startsWith(praefix)) karte.removeLayer(l.id);
  for (const s of Object.keys(karte.getStyle().sources)) if (s.startsWith(praefix)) karte.removeSource(s);
}

export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

export function legendeKategorien(el: HTMLElement, eintraege: [string, string][], notiz = '') {
  el.innerHTML = '<div class="leg-reihe">' + eintraege.map(([farbe, t]) => `<span><i style="background:${farbe}"></i>${esc(t)}</span>`).join('') + '</div>'
    + (notiz ? `<div class="leg-notiz">${notiz}</div>` : '');
}

export function auswahl(titel: string, optionen: [string, string][], wert: string, bei: (v: string) => void): HTMLElement {
  const l = document.createElement('label'); l.className = 'feld';
  l.innerHTML = `<span>${esc(titel)}</span>`;
  const s = document.createElement('select');
  for (const [v, t] of optionen) { const o = document.createElement('option'); o.value = v; o.textContent = t; s.appendChild(o); }
  s.value = wert; s.onchange = () => bei(s.value);
  l.appendChild(s); return l;
}

export function knoepfe(optionen: [string, string, boolean?][], wert: string, bei: (v: string) => void): HTMLElement {
  const d = document.createElement('div'); d.className = 'seg';
  for (const [v, t, aus] of optionen) {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = t; b.disabled = !!aus;
    b.setAttribute('aria-pressed', String(v === wert));
    b.onclick = () => { d.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); bei(v); };
    d.appendChild(b);
  }
  return d;
}
