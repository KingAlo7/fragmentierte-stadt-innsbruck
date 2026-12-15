"""Gemeinsamer Zugang zu R5 (r5py).

r5py legt die Eingabedateien unter ihrem Dateinamen in seinem Cache ab (~/.cache/r5py) und verwendet eine dort
schon vorhandene Datei gleichen Namens wieder, auch wenn sich ihr Inhalt geändert hat. Deshalb bekommt r5py jede
Datei unter einem Namen, der ihre Prüfsumme enthält: ein anderer Fahrplan hat dann immer einen anderen Namen.
"""
import hashlib, os, tempfile
from pathlib import Path


def _sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()[:16]


def eindeutig(p):
    """Symlink mit Prüfsumme im Namen, z. B. vvt-1a2b3c4d5e6f7a8b.zip."""
    p = Path(p).resolve()
    d = Path(tempfile.gettempdir()) / 'stadtsim-r5'; d.mkdir(exist_ok=True)
    ziel = d / f'{p.stem}-{_sha(p)}{p.suffix}'
    if not ziel.exists(): os.symlink(p, ziel)
    return str(ziel)


def netz(P, feeds):
    from r5py import TransportNetwork
    return TransportNetwork(eindeutig(P.osm_pbf), [eindeutig(f) for f in feeds])
