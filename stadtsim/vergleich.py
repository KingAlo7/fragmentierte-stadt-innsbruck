"""Vergleich zweier Inselkarten derselben Stadt (z. B. amtliche Realnutzung gegen den globalen OSM-Rückfall).

    python -m stadtsim.vergleich <referenz-stadtordner> <test-stadtordner> [--json ausgabe.json]

Beide daten/bloecke.geojson werden auf ein 10-m-Raster gebracht (im Bezugssystem der Referenz). Ausgegeben werden
für die Hauptkategorien und für die Bauformen des Wohnens: Gesamtübereinstimmung (Anteil gleich eingeordneter Fläche
in der Vereinigung beider Siedlungsgebiete), je Kategorie IoU (Schnitt/Vereinigung), Treffer- und Genauigkeitsquote
(recall/precision) und die Fläche in ha. So lässt sich beziffern, wie gut eine Stadt ohne amtliche Daten abgebildet ist.
"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import shape
from stadtsim.profil import lade

RES = 10.0


def raster(P, Pref, ebene, keys, x0, y1, w, h):
    img = Image.new('I', (w, h), 0); dr = ImageDraw.Draw(img)
    for f in P.json('daten', 'bloecke.geojson')['features']:
        pr = f['properties']
        if pr['ebene'] != ebene or pr['cat'] not in keys: continue
        g = Pref.proj.zu_m(shape(f['geometry']))
        for p in getattr(g, 'geoms', [g]):
            px = lambda r: [((x - x0) / RES, (y1 - y) / RES) for x, y in r.coords]
            dr.polygon(px(p.exterior), fill=keys.index(pr['cat']) + 1)
            for r in p.interiors: dr.polygon(px(r), fill=0)
    return np.array(img, dtype=np.int32)


def vergleich(ref, test):
    A, B = lade(ref), lade(test)
    s, w_, n, e = A.bbox
    x0, y0 = A.proj.xy(w_, s); x1, y1 = A.proj.xy(e, n)
    W, H = int((x1 - x0) / RES) + 1, int((y1 - y0) / RES) + 1
    out = {}
    for ebene, keys in (('haupt', ['wohnen', 'gewerbe', 'konsum', 'bildung', 'erholung', 'barriere']),
                        ('wohnen', ['gehoben', 'gemischt', 'gross'])):
        ra, rb = raster(A, A, ebene, keys, x0, y1, W, H), raster(B, A, ebene, keys, x0, y1, W, H)
        u = (ra > 0) | (rb > 0)
        z = {'uebereinstimmung': round(float((ra[u] == rb[u]).mean()), 3),
             'nur_referenz_ha': round(float(((ra > 0) & (rb == 0)).sum()) * RES * RES / 1e4),
             'nur_test_ha': round(float(((rb > 0) & (ra == 0)).sum()) * RES * RES / 1e4), 'kategorien': {}}
        for i, k in enumerate(keys, 1):
            a, b = ra == i, rb == i
            if not (a.any() or b.any()): continue
            tp = float((a & b).sum())
            z['kategorien'][k] = {'iou': round(tp / float((a | b).sum()), 3), 'recall': round(tp / max(float(a.sum()), 1), 3),
                                  'precision': round(tp / max(float(b.sum()), 1), 3),
                                  'ha_referenz': round(float(a.sum()) * RES * RES / 1e4), 'ha_test': round(float(b.sum()) * RES * RES / 1e4)}
        out[ebene] = z
    return out


if __name__ == '__main__':
    r = vergleich(sys.argv[1], sys.argv[2])
    for ebene, z in r.items():
        print(f"== {ebene}: Übereinstimmung {z['uebereinstimmung']:.0%} (nur Referenz {z['nur_referenz_ha']} ha, nur Test {z['nur_test_ha']} ha)")
        for k, v in z['kategorien'].items():
            print(f"   {k:9} IoU {v['iou']:.2f}  Treffer {v['recall']:.0%}  Genauigkeit {v['precision']:.0%}  ha {v['ha_referenz']:5} → {v['ha_test']:5}")
    if '--json' in sys.argv:
        json.dump(r, open(sys.argv[sys.argv.index('--json') + 1], 'w', encoding='utf8'), ensure_ascii=False, indent=1)
