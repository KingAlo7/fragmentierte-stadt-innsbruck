"""Gemeinsamer Zugang zu R5 (r5py).

r5py legt die Eingabedateien unter ihrem Dateinamen in seinem Cache ab (~/.cache/r5py) und verwendet eine dort
schon vorhandene Datei gleichen Namens wieder, auch wenn sich ihr Inhalt geändert hat. Deshalb bekommt r5py jede
Datei unter einem Namen, der ihre Prüfsumme enthält: ein anderer Fahrplan hat dann immer einen anderen Namen.
"""
import csv, datetime, hashlib, io, os, tempfile, zipfile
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


def gtfs_dateien(P):
    return [P.pfad(g) for g in P['quellen'].get('gtfs', []) if P.pfad(g).exists()]


def gtfs_zeitraum(fn):
    """Erster und letzter Tag, an dem der Feed Fahrten hat (calendar.txt und calendar_dates.txt)."""
    tage = []
    with zipfile.ZipFile(fn) as z:
        namen = set(z.namelist())
        if 'calendar.txt' in namen:
            for r in csv.DictReader(io.TextIOWrapper(z.open('calendar.txt'), 'utf-8-sig')):
                tage += [r['start_date'], r['end_date']]
        if 'calendar_dates.txt' in namen:
            for r in csv.DictReader(io.TextIOWrapper(z.open('calendar_dates.txt'), 'utf-8-sig')):
                if r['exception_type'] == '1': tage.append(r['date'])
    tage = sorted(tage)
    d = lambda s: datetime.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    return d(tage[0]), d(tage[-1])


def stichtage(P, feeds):
    """Werktag (Dienstag) und Sonntag. Fest im Profil oder: erster Dienstag eine Woche nach Beginn aller Feeds."""
    E = P['erreichbarkeit']
    if E.get('stichtag'):
        di = datetime.date.fromisoformat(E['stichtag'])
    else:
        beginn = max([gtfs_zeitraum(f)[0] for f in feeds], default=datetime.date.fromisoformat(E['stichtag_ohne_gtfs']))
        di = beginn + datetime.timedelta(days=7)
        while di.weekday() != 1: di += datetime.timedelta(days=1)
    so = di + datetime.timedelta(days=(6 - di.weekday()) % 7)
    return {'werktag': di, 'sonntag': so}
