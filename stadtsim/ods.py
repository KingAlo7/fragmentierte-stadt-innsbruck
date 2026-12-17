"""OpenDocument-Tabellen (.ods) ohne Zusatzpaket lesen: je Blatt eine Liste von Zeilen (Zahl, Text oder None).

Statistik Austria veröffentlicht Immobilienpreise und den Tabellenband Wohnen als .ods. Wiederholte Zellen und Zeilen
(number-columns-repeated, number-rows-repeated) werden ausgeschrieben, aber begrenzt, damit leere Formatierungsbereiche
am Blattende keine Millionen Zellen erzeugen.
"""
import zipfile
import xml.etree.ElementTree as ET

T = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
X = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
O = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'


def lesen(pfad, max_wdh=64):
    wurzel = ET.fromstring(zipfile.ZipFile(pfad).read('content.xml'))
    blaetter = {}
    for t in wurzel.iter(T + 'table'):
        zeilen = []
        for zeile in t.iter(T + 'table-row'):
            z = []
            for c in zeile:
                n = min(int(c.get(T + 'number-columns-repeated', '1')), max_wdh)
                v = c.get(O + 'value')
                text = ' '.join(''.join(p.itertext()) for p in c.iter(X + 'p')).strip()
                z += [float(v) if v is not None else (text or None)] * n
            while z and z[-1] is None: z.pop()
            if z: zeilen += [z] * min(int(zeile.get(T + 'number-rows-repeated', '1')), max_wdh)
        blaetter[t.get(T + 'name')] = zeilen
    return blaetter


def zahl(x):
    """Zahl aus einer Zelle; '-', '–', '.' u. Ä. (gesperrt oder nicht vorhanden) -> None."""
    if isinstance(x, (int, float)): return float(x)
    if isinstance(x, str):
        try: return float(x.replace('.', '').replace(',', '.').strip())
        except ValueError: return None
    return None
