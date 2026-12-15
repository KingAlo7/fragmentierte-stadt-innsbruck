"""Stadtprofil laden: staedte/_vorgaben.toml, darüber staedte/<stadt>/stadt.toml, dazu texte.toml und zaehlstellen.toml."""
import json, math, sys, tomllib
import numpy as np
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
STAEDTE = WURZEL / 'staedte'


def _mische(basis, oben):
    out = dict(basis)
    for k, v in oben.items():
        out[k] = _mische(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _toml(p):
    return tomllib.load(open(p, 'rb')) if p.exists() else {}


class Projektion:
    """Metrisches Bezugssystem der Stadt. Alle Längen, Flächen und Abstände werden in Metern gerechnet.

    projektion = "utm"   (Vorgabe) UTM-Zone der Gebietsmitte (WGS 84, EPSG 326xx/327xx) oder gebiet.epsg
    projektion = "lokal" Näherung um eine feste Breite: x = Länge · 111320 · cos(breite0), y = Breite · 111320.
                         So hat das Werkzeug bis Dezember 2026 gerechnet; bleibt für Vergleiche erhalten.
    kx, ky: Meter je Grad Länge bzw. Breite in der Gebietsmitte (nur für grobe Suchradien)."""
    def __init__(self, gebiet):
        s, w, n, e = gebiet['bbox']
        lat_c, lon_c = (s + n) / 2, (w + e) / 2
        self.art = gebiet.get('projektion', 'utm')
        if self.art == 'lokal':
            self.breite0 = gebiet.get('breite0', lat_c)
            self.ky = 111320.0
            self.kx = 111320 * math.cos(math.radians(self.breite0))
            self.epsg = None
        elif self.art == 'utm':
            from pyproj import Transformer
            zone = int((lon_c + 180) // 6) + 1
            self.epsg = gebiet.get('epsg') or (32600 if lat_c >= 0 else 32700) + zone
            self._hin = Transformer.from_crs(4326, self.epsg, always_xy=True)
            self._rueck = Transformer.from_crs(self.epsg, 4326, always_xy=True)
            x0, y0 = self.xy(lon_c, lat_c)
            self.kx = math.hypot(*(np.subtract(self.xy(lon_c + 0.01, lat_c), (x0, y0)))) / 0.01
            self.ky = math.hypot(*(np.subtract(self.xy(lon_c, lat_c + 0.01), (x0, y0)))) / 0.01
        else:
            raise SystemExit(f'unbekannte projektion: {self.art}')

    def xy(self, lon, lat):
        """Länge, Breite (Zahlen oder Arrays) -> x, y in Metern."""
        if self.art == 'lokal': return lon * self.kx, lat * self.ky
        return self._hin.transform(lon, lat)

    def ll(self, x, y):
        """x, y in Metern -> Länge, Breite."""
        if self.art == 'lokal': return x / self.kx, y / self.ky
        return self._rueck.transform(x, y)

    def _geo(self, g, f):
        import shapely
        def t(c):
            a, b = f(c[:, 0], c[:, 1])
            return np.column_stack([a, b])
        return shapely.transform(g, t)

    def zu_m(self, g): return self._geo(g, self.xy)
    def zu_ll(self, g): return self._geo(g, self.ll)

    def punkte_m(self, latlon):
        """Liste von (Breite, Länge) -> Array (n, 2) mit x, y."""
        a = np.asarray(latlon, float).reshape(-1, 2)
        return np.column_stack(self.xy(a[:, 1], a[:, 0]))


class Profil:
    def __init__(self, ordner):
        self.ordner = Path(ordner).resolve()
        self.id = self.ordner.name
        self.cfg = _mische(_toml(STAEDTE / '_vorgaben.toml'), _toml(self.ordner / 'stadt.toml'))
        self.texte = _toml(self.ordner / 'texte.toml')
        self.zaehl = _toml(self.ordner / 'zaehlstellen.toml')
        g = self.cfg['gebiet']
        self._proj = None
        self.par = self.cfg.get('parameter', {})

    @property
    def bbox(self):
        """Untersuchungsgebiet (Süd, West, Nord, Ost): aus gebiet.bbox oder aus den Grenzen (daten/boundaries.geojson)
        plus gebiet.puffer_grad. Für eine neue Stadt genügt so die OSM-Relation der Kernstadt."""
        if getattr(self, '_bbox', None): return self._bbox
        g = self.cfg['gebiet']
        if g.get('bbox') and any(g['bbox']):
            self._bbox = tuple(g['bbox']); return self._bbox
        fn = self.daten('boundaries.geojson')
        if not fn.exists(): raise SystemExit('Kein Untersuchungsgebiet: weder gebiet.bbox noch daten/boundaries.geojson (Schritt grenzen)')
        import shapely
        from shapely.geometry import shape
        u = shapely.union_all([shape(f['geometry']) for f in self.json('daten', 'boundaries.geojson')['features']])
        w, s, e, n = u.bounds; p = g.get('puffer_grad', 0.005)
        self._bbox = (round(s - p, 4), round(w - p, 4), round(n + p, 4), round(e + p, 4))
        return self._bbox

    @property
    def proj(self):
        if self._proj is None:
            self._proj = Projektion(dict(self.cfg['gebiet'], bbox=list(self.bbox)))
        return self._proj

    def __getitem__(self, k):
        return self.cfg[k]

    def pfad(self, *teile):
        """Pfad relativ zum Ordner der Stadt."""
        return self.ordner.joinpath(*teile)

    def json(self, *teile):
        return json.load(open(self.pfad(*teile), encoding='utf8'))

    def im_gebiet(self, lat, lon):
        s, w, n, e = self._bbox if getattr(self, '_bbox', None) else self.bbox
        return s <= lat <= n and w <= lon <= e

    # feste Ablage innerhalb des Stadtordners
    @property
    def osm_pbf(self): return self.pfad(self.cfg['quellen']['osm_pbf'])
    def osm(self, art): return self.pfad('roh', 'osm', art + '.json')        # bld, poi, lu
    def tiris(self, art): return self.pfad('roh', 'tiris', art + '.geojson')  # landnutzung, gebaeude
    def daten(self, name): return self.pfad('daten', name)


def lade(stadt):
    p = Path(stadt)
    ordner = p if (p / 'stadt.toml').exists() else STAEDTE / stadt
    if not (ordner / 'stadt.toml').exists():
        raise SystemExit(f'Kein Stadtprofil: {ordner / "stadt.toml"}')
    return Profil(ordner)


def aus_argv():
    """Für die Schritte: python -m stadtsim.schritte.<schritt> <stadt> [weitere Argumente]."""
    if len(sys.argv) < 2:
        raise SystemExit(f'Aufruf: python -m {sys.modules["__main__"].__spec__.name} <stadt>')
    return lade(sys.argv[1])
