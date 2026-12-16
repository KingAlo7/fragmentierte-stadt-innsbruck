"""Anbindung der Außenzonen an das Straßennetz: Wahl der Ein- bzw. Ausfahrt am Netzrand nach der Gesamtfahrzeit.

Gesamtzeit = Zeit außerhalb des Netzes (Luftlinie Zone–Randknoten × Umwegfaktor / Tempo nach Straßenklasse am Rand)
           + Zeit im Netz (freie Fahrt, kürzester Weg zwischen Randknoten und Ort im Gebiet).
Wahl per Logit mit Streuung [anbindung].streuung_min (Stufe L: übliche Anbindung externer Zonen in Verkehrsmodellen,
hier mit Routenzeit statt fester Zuordnung). So nimmt Fernverkehr die Autobahn, Nahverkehr aus dem Nachbarort die
Landesstraße.
"""
import numpy as np, pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

KLASSEN_RANG = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'motorway_link', 'trunk_link', 'primary_link',
                'secondary_link', 'tertiary_link', 'unclassified', 'residential', 'living_street']


class Anbindung:
    def __init__(self, K, L, kx, ky, cfg, rng):
        """K, L: strassen_knoten/-links; kx, ky: Knotenkoordinaten in Metern (gleiche Projektion wie später die Zonen)."""
        self.cfg, self.rng = cfg, rng
        self.kx, self.ky = np.asarray(kx), np.asarray(ky)
        n = len(K)
        t = (L['laenge_m'] / (L['v_kmh'].clip(lower=5) / 3.6)).to_numpy()
        G = csr_matrix((t, (L['von'].to_numpy(), L['nach'].to_numpy())), shape=(n, n))
        self.ein = np.flatnonzero(K['einfahrt'].to_numpy()); self.aus = np.flatnonzero(K['ausfahrt'].to_numpy())
        self.t_ein = dijkstra(G, indices=self.ein).astype(np.float32)          # Randknoten -> alle Knoten
        self.t_aus = dijkstra(G.T.tocsr(), indices=self.aus).astype(np.float32)  # alle Knoten -> Randknoten
        # Tempo außerhalb nach der höchsten Straßenklasse am Randknoten
        rang = {k: i for i, k in enumerate(KLASSEN_RANG)}
        r = L['klasse'].map(rang).fillna(len(rang)).to_numpy()
        best = np.full(n, len(rang), float)
        np.minimum.at(best, L['von'].to_numpy(), r); np.minimum.at(best, L['nach'].to_numpy(), r)
        v = cfg['tempo_aussen_kmh']
        kl = np.array(KLASSEN_RANG + ['residential'])[best.astype(int)]
        self.v_aussen = np.array([v.get(k.replace('_link', ''), v['sonst']) for k in kl], float)

    def _waehle(self, kand, t_netz, zx, zy):
        """t_netz: (Fahrten, Kandidaten) Sekunden im Netz; zx, zy: Zonenmittelpunkte der Fahrten."""
        d = np.hypot(zx[:, None] - self.kx[kand][None, :], zy[:, None] - self.ky[kand][None, :]) * self.cfg['umweg']
        t = d / (self.v_aussen[kand][None, :] / 3.6) + t_netz
        u = -t / 60 / self.cfg['streuung_min'] + self.rng.gumbel(size=t.shape)
        u[~np.isfinite(t)] = -np.inf
        return kand[np.argmax(u, axis=1)]

    def einfahrt(self, ziel_knoten, zx, zy, block=5000):
        out = np.empty(len(ziel_knoten), np.int64)
        for a in range(0, len(out), block):
            s = slice(a, a + block)
            out[s] = self._waehle(self.ein, self.t_ein[:, ziel_knoten[s]].T, np.asarray(zx)[s], np.asarray(zy)[s])
        return out

    def ausfahrt(self, start_knoten, zx, zy, block=5000):
        out = np.empty(len(start_knoten), np.int64)
        for a in range(0, len(out), block):
            s = slice(a, a + block)
            out[s] = self._waehle(self.aus, self.t_aus[:, start_knoten[s]].T, np.asarray(zx)[s], np.asarray(zy)[s])
        return out
