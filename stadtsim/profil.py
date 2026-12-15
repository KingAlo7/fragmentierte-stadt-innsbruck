"""Stadtprofil laden: staedte/_vorgaben.toml, darüber staedte/<stadt>/stadt.toml, dazu texte.toml und zaehlstellen.toml."""
import json, math, sys, tomllib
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
    """Metrische Näherung um eine feste Breite: x = Länge · kx, y = Breite · ky (Meter).

    Für ein Gebiet von 20–30 km ist der Fehler kleiner als 0,1 %. Ein echtes UTM-Bezugssystem folgt
    als eigener Schritt, weil es die Prüfwerte leicht verschiebt (Plan, Phase 0)."""
    def __init__(self, breite0):
        self.breite0 = breite0
        self.ky = 111320.0
        self.kx = 111320 * math.cos(math.radians(breite0))


class Profil:
    def __init__(self, ordner):
        self.ordner = Path(ordner).resolve()
        self.id = self.ordner.name
        self.cfg = _mische(_toml(STAEDTE / '_vorgaben.toml'), _toml(self.ordner / 'stadt.toml'))
        self.texte = _toml(self.ordner / 'texte.toml')
        self.zaehl = _toml(self.ordner / 'zaehlstellen.toml')
        g = self.cfg['gebiet']
        self.bbox = tuple(g['bbox'])                      # Süd, West, Nord, Ost
        self.proj = Projektion(g['breite0'])
        self.par = self.cfg.get('parameter', {})

    def __getitem__(self, k):
        return self.cfg[k]

    def pfad(self, *teile):
        """Pfad relativ zum Ordner der Stadt."""
        return self.ordner.joinpath(*teile)

    def json(self, *teile):
        return json.load(open(self.pfad(*teile), encoding='utf8'))

    def im_gebiet(self, lat, lon):
        s, w, n, e = self.bbox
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
