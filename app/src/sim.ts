// Live-Simulation über den lokalen stadtsim-server (WebSocket). Auf GitHub Pages gibt es keinen Server: dann ausgeblendet.
import { esc } from './ansichten/basis';

interface Kennzahlen { zeit_text: string; seed: number; werte: Record<string, number> }
let ws: WebSocket | null = null;

export function simPanel(el: HTMLElement, stadt: string) {
  ws?.close();
  el.innerHTML = `<div class="zeit" id="sim-zeit">–</div>
    <div class="seg"><button type="button" data-a="start">▶ Start</button><button type="button" data-a="pause">❚❚</button><button type="button" data-a="schritt">+15 min</button></div>
    <table class="tab" id="sim-werte"></table>
    <p class="klein">Rechenkern (Rust) mit festem Seed. Bevölkerung und Betriebe sind geladen. Den simulierten Verkehrstag zeigt die Ansicht „Verkehrsfluss“; Tagesabläufe einzelner Personen über ein Gebäude im Inspektor.</p>`;
  const url = new URL(`api/sim/${stadt}?seed=1&dt=15`, document.baseURI); url.protocol = url.protocol.replace('http', 'ws');
  ws = new WebSocket(url);
  ws.onmessage = (e) => {
    const k = JSON.parse(e.data) as Kennzahlen & { fehler?: string };
    if (k.fehler) { el.querySelector('#sim-zeit')!.textContent = 'Fehler: ' + k.fehler; return; }
    el.querySelector('#sim-zeit')!.textContent = k.zeit_text;
    el.querySelector('#sim-werte')!.innerHTML = Object.entries(k.werte).map(([n, v]) => `<tr><td>${esc(n)}</td><td>${Math.round(v).toLocaleString('de-AT')}</td></tr>`).join('');
  };
  el.querySelectorAll<HTMLButtonElement>('button[data-a]').forEach((b) => (b.onclick = () => ws?.send(b.dataset.a!)));
}
