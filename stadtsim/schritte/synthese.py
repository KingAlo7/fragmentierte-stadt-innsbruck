"""Synthetische Bevölkerung: Haushalte und Personen, verortet in Wohnungen der Gebäude.

Aufruf: python -m stadtsim.schritte.synthese <stadt>
    -> daten/haushalte.parquet   id, gemeinde, gebaeude, typ, groesse
    -> daten/personen.parquet    id, haushalt, gebaeude, alter, geschlecht (1 m, 2 w), rolle
    -> daten/synthese_pruefung.json

Verfahren je Gemeinde (reproduzierbar über [synthese].seed):
1. Ziele: Personen nach Alter × Geschlecht (AT amtlich; DE Altersgruppen und Geschlecht getrennt, per IPF verknüpft),
   Haushalte nach Größe; Haushaltstyp je Größe (DE: IPF auf Größe × Typ der Gemeinde; AT: P(Typ | Größe), am Zensus 2022
   geschätzt, [synthese].typ_nach_groesse).
2. Haushalte iterativ aus dem Personenpool bilden, mit Regeln für Altersabstände (nach Gargiulo, Ternes, Huet, Deffuant
   2010, "An iterative approach for generating statistically realistic populations of households", PLoS ONE 5(1)):
   erst Paare mit Kindern und Alleinerziehende (Kinder sind knapp), dann Paare ohne Kinder, Mehrpersonenhaushalte
   ohne Kernfamilie, zuletzt Alleinlebende. Die Anstaltsbevölkerung (Einwohner minus Personen in Privathaushalten)
   wird vorab mit eigenem Altersprofil gezogen und dort verortet, wo das Raster noch Einwohner erwartet.
3. Haushalte auf die Gebäude setzen: Einfamilienhäuser zuerst, je Gebäude Haushaltsgrößen so wählen, dass die Summe
   der Personen den Einwohnern des Gebäudes (Schritt wohnungen) nahekommt; nicht mehr Haushalte als Wohnungen. Bei gleicher
   Größe entscheidet der Haushaltstyp mit: in Deutschland nach den Anteilen der Haushaltstypen der 100-m-Zelle (Zensus
   2022), sonst nach Wohnungsgröße, Ein-/Zweifamilienhaus und Entfernung zur Stadtmitte ([synthese].typ_lage).
   Danach gleicht ein Tausch- und Verschiebeschritt die Summen je 100-m-Zelle an das Raster an.
"""
import json, zlib
import numpy as np, pandas as pd
from stadtsim.profil import aus_argv

P = aus_argv()
S = P.cfg['synthese']
gem = json.load(open(P.daten('bevoelkerung_gemeinden.json'), encoding='utf8'))['gemeinden']
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'zelle_n', 'zelle_e', 'wohnungen', 'einwohner'])
r = pd.read_parquet(P.daten('bevoelkerung_raster.parquet'), columns=['n', 'e', 'gemeinde'])
zelle_gem = dict(zip(zip(r['n'], r['e']), r['gemeinde']))
gw['gemeinde'] = [zelle_gem.get(k) for k in zip(gw['zelle_n'], gw['zelle_e'])]
gw = gw[gw['wohnungen'] > 0]
TYP = ['allein', 'paar', 'paar_kinder', 'alleinerziehend', 'mehrpersonen']

# --- Lagemerkmale je Gebäude für die Wahl des Haushaltstyps ---------------------------------------------------------------
def _typ_gewichte():
    """Gewicht je Gebäude und Haushaltstyp (relativ, Mittel um 1): Zensus-Zelle (DE) oder Lagemodell ([synthese].typ_lage)."""
    import geopandas as gpd, shapely
    from stadtsim.profil import STAEDTE
    gb = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat'])
    wb = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'wohnungen', 'wohn_bgf_m2'])
    f = gw[['id']].merge(gb, on='id', how='left').merge(wb, on='id', how='left')
    x, y = P.proj.xy(f['lon'].to_numpy(), f['lat'].to_numpy())
    # Stadtmitte: Stadtteil mit dem Namen der Kernstadt (Innenstadt), sonst Schwerpunkt der Wohnungen
    mitte = None
    for ft in P.json('daten', 'boundaries.geojson')['features']:
        if ft['properties'].get('kind') == 'stadtteil' and ft['properties'].get('name') == P.cfg.get('kernstadt_stadtteil'):
            c = shapely.geometry.shape(ft['geometry']).representative_point(); mitte = P.proj.xy(c.x, c.y)
    if mitte is None: mitte = (np.average(x, weights=f['wohnungen']), np.average(y, weights=f['wohnungen']))
    dist = np.hypot(np.asarray(x) - mitte[0], np.asarray(y) - mitte[1]) / 1000
    fl = (f['wohn_bgf_m2'] * 0.8 / f['wohnungen'].clip(lower=1)).clip(25, 400).to_numpy()
    X = np.column_stack([np.ones(len(f)), np.log(fl), (f['wohnungen'] <= 2).to_numpy(float), np.log1p(dist)])
    L = S['typ_lage']
    anteil = np.column_stack([np.clip(X @ np.array(L[t]), 0.01, None) for t in TYP])
    quelle = np.full(len(f), 'lage', dtype=object)
    zz = NAT_DE / 'gitter_hh_typ.parquet'
    if P.cfg.get('land') == 'DE' and zz.exists():
        from pyproj import Transformer
        lx, ly = Transformer.from_crs(4326, 3035, always_xy=True).transform(f['lon'].to_numpy(), f['lat'].to_numpy())
        zelle = (np.floor(ly / 100).astype(np.int64) * 100) * 10_000_000 + np.floor(lx / 100).astype(np.int64) * 100
        t = pd.read_parquet(zz); t['zelle'] = t['n'].astype(np.int64) * 10_000_000 + t['e'].astype(np.int64)
        t = t.set_index('zelle').reindex(pd.Index(zelle))
        sp = ['EinpersHH_SingleHH', 'Paare_ohneKind', 'Paare_mitKind', 'Alleinerziehende', 'MehrpersHHohneKernfam']
        z = t[sp].fillna(0).to_numpy(float); n_ = t['insgesamt'].fillna(0).to_numpy(float)
        ok = n_ >= 3
        anteil[ok] = (z[ok] + 0.5) / (n_[ok, None] + 2.5)   # gesperrte Felder (–) zählen als 0, leicht geglättet
        quelle[ok] = 'zensus'
        gh = NAT_DE / 'gitter_haushalte.parquet'
        if gh.exists():   # Haushaltsgrößen der Zelle (Zensus): Anteile 1..6+ je Gebäude
            hz = pd.read_parquet(gh); hz['zelle'] = hz['n'].astype(np.int64) * 10_000_000 + hz['e'].astype(np.int64)
            hz = hz.set_index('zelle').reindex(pd.Index(zelle))
            gs = hz[['1_Person', '2_Personen', '3_Personen', '4_Personen', '5_Personen', '6_Personen_und_mehr']].fillna(0).to_numpy(float)
            m_ = hz['insgesamt'].fillna(0).to_numpy(float) >= 3
            for i_, gid_ in enumerate(f['id']):
                if m_[i_]: GROESSE_ZELLE[int(gid_)] = (gs[i_] + 0.3) / (gs[i_].sum() + 1.8)
    rel = anteil / anteil.mean(0)
    return {int(i): dict(zip(TYP, r)) for i, r in zip(f['id'], rel)}, pd.Series(quelle).value_counts().to_dict()


NAT_DE = __import__('stadtsim.profil', fromlist=['STAEDTE']).STAEDTE / '_national' / 'DE'
GROESSE_ZELLE = {}   # Gebäude -> Anteile der Haushaltsgrößen 1..6+ seiner Zensus-Zelle (nur DE)
TYP_GEWICHT, TYP_QUELLE = _typ_gewichte()
A = 101   # Alter 0..100


def ipf(saat, zeilen, spalten, n=50):
    m = saat.astype(float).copy()
    for _ in range(n):
        m *= (zeilen / np.maximum(m.sum(1), 1e-12))[:, None]
        m *= (spalten / np.maximum(m.sum(0), 1e-12))[None, :]
    return m


def runden(x, summe=None):
    """Nichtnegative Werte ganzzahlig runden, Summe erhalten (größter Rest)."""
    x = np.maximum(np.asarray(x, float), 0); n = int(round(x.sum() if summe is None else summe))
    b = np.floor(x).astype(int); rest = n - b.sum()
    if rest > 0: b[np.argsort(-(x - b))[:rest]] += 1
    return b


def zielpersonen(d):
    a = d['alter']
    if 'm' in a: return np.array([a['m'], a['w']], float)
    gr = a['gruppen'] + [A]; ges = np.array([v or 0 for v in a['gesamt']], float)
    # Form innerhalb der Gruppen: 5-Jahres-Gruppen des Zensus-Gitters, sonst gleichmäßig; ab 90 abnehmend
    form = np.ones(A)
    if a.get('gitter_5j'):
        g5 = np.array(a['gitter_5j'], float)
        form[:90] = np.repeat(g5[:18] / 5, 5)
        form[90:] = g5[18] * np.exp(-0.25 * np.arange(A - 90)) / np.exp(-0.25 * np.arange(A - 90)).sum()
    else:
        form[75:] = np.exp(-0.09 * np.arange(A - 75))   # offene Klasse 75+: abnehmend nach einer Sterbetafel-Form
    form = np.maximum(form, 1e-6)
    alter = np.zeros(A)
    for i in range(len(gr) - 1):
        lo, hi = gr[i], min(gr[i + 1], A)
        alter[lo:hi] = ges[i] * form[lo:hi] / form[lo:hi].sum()
    alter *= d['einwohner'] / max(alter.sum(), 1)
    fr = np.clip(0.49 + 0.0 * np.arange(A), 0, 1); fr[60:] = np.linspace(0.51, 0.75, A - 60)   # Frauenanteil nach Alter (Saat)
    m_, w_ = (a.get('maennlich') or d['einwohner'] / 2), (a.get('weiblich') or d['einwohner'] / 2)
    sx = np.array([m_, w_], float) * d['einwohner'] / (m_ + w_)
    return ipf(np.vstack([1 - fr, fr]), sx, alter).astype(float)


def anteil(d):
    """Anteil der Gemeinde im Untersuchungsgebiet (nach Rastereinwohnern)."""
    return d.get('einwohner_im_gebiet', d['einwohner_raster']) / max(d['einwohner_raster'], 1)


def zielhaushalte(d):
    """-> Matrix Größe (1..6+) × Typ, ganzzahlig."""
    h = d['haushalte']; gr = np.array([v or 0 for v in h['groessen']], float) * anteil(d)
    saat = np.array(S['typ_nach_groesse'], float)
    if h.get('typen') and all(v is not None for v in h['typen']):
        ty = np.array(h['typen'], float); ty *= gr.sum() / max(ty.sum(), 1)
        m = ipf(saat * gr[:, None] + 1e-9 * (saat > 0), gr, ty)
    else:
        m = saat * gr[:, None]
    return runden(m.ravel(), gr.sum()).reshape(m.shape)


class Pool:
    def __init__(self, ziel, rng):
        self.n = runden(ziel.ravel()).reshape(ziel.shape); self.start = self.n.copy(); self.rng = rng; self.verschoben = 0

    def ziehen(self, sex, lo, hi, prior=None, weit=6):
        """Person mit Geschlecht sex (0/1, None = beide) und Alter in [lo, hi] ziehen; leer -> Bereich um weit erweitern."""
        for w in (0, weit, 3 * weit):
            l, h = max(0, lo - w), min(A - 1, hi + w)
            if l > h: continue
            s = [0, 1] if sex is None else [sex]
            gew = self.n[s, l:h + 1].astype(float)
            if prior is not None: gew = gew * prior[l:h + 1][None, :]
            if gew.sum() <= 0: continue
            k = self.rng.choice(gew.size, p=(gew / gew.sum()).ravel())
            sx, a = s[k // (h - l + 1)], l + k % (h - l + 1)
            self.n[sx, a] -= 1
            if w: self.verschoben += 1
            return sx, a
        return None


def haushalte_bilden(d, rng):
    pool = Pool(zielpersonen(d) * anteil(d), rng)
    hm = zielhaushalte(d)
    groessen_6 = S['groessen_6plus']
    alter = np.arange(A)
    kind_prior = np.where(alter < 18, 1.0, np.where(alter < 25, 0.25, 0.04))
    paar_prior = np.where(alter < 23, 0.3, 1.0)
    hh, pers = [], []

    def neu(typ, mitglieder):
        if not mitglieder: return
        hh.append((TYP[typ], len(mitglieder)))
        for sx, a, rolle in mitglieder: pers.append((len(hh) - 1, a, sx + 1, rolle))

    def groesse(gi):
        return gi + 1 if gi < 5 else int(rng.choice(len(groessen_6), p=np.array(groessen_6) / sum(groessen_6))) + 6

    def familie(k, eltern_sex):
        """Familie mit k Kindern: erstes Kind ziehen, Mutter (bzw. Elternteil) über den Altersabstand, dann die Geschwister."""
        k1 = pool.ziehen(None, 0, 40, kind_prior, weit=0)
        if not k1: return []
        lo, hi = k1[1] + S['mutter_min_alter_geburt'], k1[1] + S['mutter_max_alter_geburt']
        e = pool.ziehen(eltern_sex, lo, hi, np.exp(-0.5 * ((alter - k1[1] - S['mutter_alter_geburt_mittel']) / S['mutter_alter_geburt_sd']) ** 2), weit=0)
        if not e: pool.n[k1[0], k1[1]] += 1; return []
        mit = [(*e, 'elternteil'), (*k1, 'kind')]
        for _ in range(k - 1):
            x = pool.ziehen(None, max(0, e[1] - S['mutter_max_alter_geburt']), max(0, e[1] - S['mutter_min_alter_geburt']),
                            kind_prior * np.exp(-0.5 * ((alter - k1[1]) / S['geschwister_abstand_sd']) ** 2), weit=0)
            if x: mit.append((*x, 'kind'))
        return mit

    # 0. Anstalten (Heime, Studentenheime): Personen, die nicht in Privathaushalten leben, mit eigenem Altersprofil
    n_privat = sum(hm[gi].sum() * (gi + 1 if gi < 5 else 6 + np.dot(range(len(groessen_6)), groessen_6) / sum(groessen_6)) for gi in range(6))
    anstalt = []
    stuetz = np.array(S['anstalt_alter_gewichte'], float)   # [Alter, Gewicht]
    a_prior = np.interp(alter, stuetz[:, 0], stuetz[:, 1])
    for _ in range(max(0, int(round(pool.n.sum() - n_privat)))):
        x = pool.ziehen(None, 0, 100, a_prior)
        if x: anstalt.append((x[1], x[0] + 1))

    # 1. Paare mit Kindern, große Familien zuerst
    for gi in range(5, -1, -1):
        for _ in range(hm[gi, 2]):
            mit = familie(max(groesse(gi) - 2, 1), 1)
            if not mit: continue
            m = mit[0]
            v = pool.ziehen(0, m[1] + 2 - 3, m[1] + 2 + 4, None, weit=4)
            if v: mit.insert(1, (*v, 'elternteil'))
            neu(2, mit)
    # 2. Alleinerziehende
    for gi in range(5, -1, -1):
        for _ in range(hm[gi, 3]):
            sx = 1 if rng.random() < S['alleinerziehend_anteil_muetter'] else 0
            mit = familie(max(groesse(gi) - 1, 1), sx)
            if mit: neu(3, mit)
    # 3. Paare ohne (weitere) Kinder; Personen über zwei: weitere Angehörige jeden Alters
    for gi in range(6):
        for _ in range(hm[gi, 1]):
            k = max(groesse(gi), 2); mit = []
            w = pool.ziehen(1, 18, 100, paar_prior)
            if not w: continue
            mit.append((*w, 'partner'))
            m = pool.ziehen(0, w[1] + 2 - 4, w[1] + 2 + 5, None, weit=5)
            if m: mit.append((*m, 'partner'))
            for _ in range(k - 2):
                x = pool.ziehen(None, 0, 100)
                if x: mit.append((*x, 'angehoerig'))
            neu(1, mit)
    # 4. Mehrpersonenhaushalte ohne Kernfamilie (Wohngemeinschaften, Geschwister, Mehrgenerationen ohne Paar)
    for gi in range(6):
        for _ in range(hm[gi, 4]):
            k = max(groesse(gi), 2); mit = []
            a0 = pool.ziehen(None, 18, 100)
            if not a0: continue
            mit.append((*a0, 'mitglied'))
            for _ in range(k - 1):
                x = pool.ziehen(None, max(18, a0[1] - 8), a0[1] + 8)
                if x: mit.append((*x, 'mitglied'))
            neu(4, mit)
    # 5. Alleinlebende
    for _ in range(hm[0, 0]):
        x = pool.ziehen(None, 18, 100)
        if x: neu(0, [(*x, 'allein')])
    # übrige Kinder unter 18: zu Familien mit passendem Mutteralter; übrige Erwachsene: Anstalten
    eltern = {}
    for hi_, a, sx, rolle in pers:
        if rolle == 'elternteil' and sx == 2: eltern.setdefault(a, []).append(hi_)
    for sx in (0, 1):
        for a in range(18):
            for _ in range(pool.n[sx, a]):
                kand = [h for ma in range(a + S['mutter_min_alter_geburt'], a + S['mutter_max_alter_geburt'] + 1) for h in eltern.get(ma, [])]
                if not kand: continue
                h = kand[rng.integers(len(kand))]; pers.append((h, a, sx + 1, 'kind'))
                hh[h] = (hh[h][0], hh[h][1] + 1); pool.n[sx, a] -= 1
    anstalt += [(a, sx + 1) for sx in (0, 1) for a in range(A) for _ in range(pool.n[sx, a])]   # Rest
    return hh, pers, anstalt, pool, hm


def setzen(hh, geb, rng):
    """Haushalte (Liste (typ, größe)) auf Gebäude (DataFrame id, wohnungen, einwohner) verteilen -> Gebäude-ID je Haushalt."""
    ziel = np.full(len(hh), -1, dtype=np.int64)
    eimer = {}   # Größe -> Typ -> Haushalte
    for i in rng.permutation(len(hh)): eimer.setdefault(hh[i][1], {}).setdefault(hh[i][0], []).append(i)
    groessen = sorted(eimer)

    def nimm(s, gid=None):
        verf = [g for g in groessen if any(eimer[g].values())]
        if not verf: return None
        g = min(verf, key=lambda x: (abs(x - s), x))
        zg = GROESSE_ZELLE.get(gid) if gid is not None else None
        if zg is not None:   # DE: Nachbargröße nach der Größenverteilung der Zensus-Zelle (± 1 Person)
            nah = [x for x in verf if abs(x - s) <= 1]
            if len(nah) > 1:
                p = np.array([zg[min(x, 6) - 1] * (0.6 if x != g else 1.0) for x in nah]); p /= p.sum()
                g = nah[rng.choice(len(nah), p=p)]
        typen = [t for t, l in eimer[g].items() if l]
        if len(typen) > 1 and gid is not None:
            w = TYP_GEWICHT.get(gid, {})
            p = np.array([len(eimer[g][t]) * w.get(t, 1.0) for t in typen]); p /= p.sum()
            t = typen[rng.choice(len(typen), p=p)]
        else:
            t = typen[0]
        return eimer[g][t].pop()

    frei = {}
    # erst alle Einfamilienhäuser (brauchen passende Familiengrößen), dann die übrigen; Über- und Unterdeckung eines
    # Gebäudes wird an das nächste Mehrfamilienhaus derselben Rasterzelle weitergegeben, damit die Zellsumme dem Raster folgt
    zelle = (geb['zelle_n'].to_numpy().astype(np.int64) * 10_000_000 + geb['zelle_e'].to_numpy())
    w = geb['wohnungen'].to_numpy()
    reihenfolge = np.concatenate([np.flatnonzero(w == 1), np.flatnonzero(w > 1)])
    mittel = sum(h[1] for h in hh) / max(len(hh), 1)
    uebertrag = {}
    for j in reihenfolge:
        gid, d, p = int(geb['id'].iat[j]), int(geb['wohnungen'].iat[j]), int(geb['einwohner'].iat[j])
        bedarf = p + (uebertrag.get(zelle[j], 0) if d > 1 else 0)   # Mehrfamilienhäuser gleichen die Zelle aus
        slots = min(d, max(1 if bedarf > 0 else 0, round(bedarf / mittel)))
        n = 0
        for k in range(slots):
            if bedarf <= 0: break
            i = nimm(max(1, round(bedarf / (slots - k))), gid)
            if i is None: break
            ziel[i] = gid; bedarf -= hh[i][1]; n += 1
        uebertrag[zelle[j]] = bedarf
        frei[gid] = d - n
    # übrige Haushalte: zuerst in Zellen, denen noch Einwohner fehlen (größter Fehlbetrag zuerst), in Gebäude mit
    # freien Wohnungen; was dann noch übrig ist, in die Gebäude mit den meisten freien Wohnungen
    geb_zelle = dict(zip(geb['id'].astype(int), zelle))
    frei_je_zelle = {}
    for gid, v in frei.items():
        if v > 0: frei_je_zelle.setdefault(geb_zelle[gid], []).append(gid)
    for z, fehlt in sorted(uebertrag.items(), key=lambda x: -x[1]):
        for gid in frei_je_zelle.get(z, []):
            while fehlt > 0 and frei[gid] > 0:
                i = nimm(fehlt, gid)
                if i is None: break
                ziel[i] = gid; frei[gid] -= 1; fehlt -= hh[i][1]
    rest = [i for g in groessen for l in eimer.get(g, {}).values() for i in l]
    if rest:
        f = sorted(((v, k) for k, v in frei.items() if v > 0), reverse=True)
        plaetze = [k for v, k in f for _ in range(v)]
        for i, gid in zip(rest, plaetze): ziel[i] = gid
    return ziel


def ausgleichen(groesse, ort, privat, geb, rng, runden=4):
    """Zellsummen an das Soll (Einwohner der Gebäude je Rasterzelle) angleichen: Einheiten (Haushalte, Anstaltsbewohner)
    aus Zellen mit Überschuss in Zellen mit Fehlbetrag verschieben (private Haushalte nur in freie Wohnungen) oder gegen
    eine kleinere Einheit tauschen. Die Demografie ändert sich nicht, nur die Lage innerhalb der Gemeinde."""
    if not len(geb): return ort
    zelle_g = dict(zip(geb['id'].astype(int), geb['zelle_n'].astype(np.int64) * 10_000_000 + geb['zelle_e'].astype(np.int64)))
    soll = {}
    for gid, e in zip(geb['id'].astype(int), geb['einwohner']): soll[zelle_g[gid]] = soll.get(zelle_g[gid], 0) + int(e)
    frei = dict(zip(geb['id'].astype(int), geb['wohnungen'].astype(int)))
    in_zelle, rest = {}, {z: -v for z, v in soll.items()}
    for i, (n, o) in enumerate(zip(groesse, ort)):
        if o < 0: continue
        z = zelle_g[int(o)]; in_zelle.setdefault(z, []).append(i); rest[z] += n
        if privat[i]: frei[int(o)] -= 1
    geb_je_zelle = {}
    for gid, z in zelle_g.items(): geb_je_zelle.setdefault(z, []).append(gid)
    for _ in range(runden):
        defizit = sorted((z for z, r in rest.items() if r < 0), key=lambda z: rest[z])
        if not defizit: break
        bewegt = 0
        for z1 in sorted((z for z, r in rest.items() if r > 0), key=lambda z: -rest[z]):
            liste = in_zelle.get(z1, []); rng.shuffle(liste)
            for i in list(liste):
                if rest[z1] <= 0: break
                n = groesse[i]
                for z2 in defizit:
                    if rest[z2] >= 0: continue
                    luecke = min(rest[z1], -rest[z2])
                    ziel_geb = None
                    if n <= luecke:   # verschieben
                        kand = [g for g in geb_je_zelle[z2] if not privat[i] or frei[g] > 0]
                        if kand: ziel_geb = max(kand, key=lambda g: frei[g])
                    if ziel_geb is not None:
                        alt = int(ort[i])
                        if privat[i]: frei[alt] += 1; frei[ziel_geb] -= 1
                        ort[i] = ziel_geb; in_zelle[z1].remove(i); in_zelle.setdefault(z2, []).append(i)
                        rest[z1] -= n; rest[z2] += n; bewegt += 1
                        break
                    # tauschen gegen eine kleinere Einheit derselben Art (privat/Anstalt) in z2
                    tausch = next((j for j in in_zelle.get(z2, []) if privat[j] == privat[i] and 0 < n - groesse[j] <= luecke), None)
                    if tausch is not None:
                        d = n - groesse[tausch]
                        ort[i], ort[tausch] = ort[tausch], ort[i]
                        in_zelle[z1].remove(i); in_zelle[z2].remove(tausch); in_zelle[z1].append(tausch); in_zelle[z2].append(i)
                        rest[z1] -= d; rest[z2] += d; bewegt += 1
                        break
        if not bewegt: break
    return ort


HH, PERS, pr = [], [], {'gemeinden': {}}
hid = 0
for nm, d in sorted(gem.items()):
    if 'haushalte' not in d or anteil(d) < 0.005: continue
    rng = np.random.default_rng([S['seed'], zlib.crc32(nm.encode())])
    hh, pers, anstalt, pool, hm = haushalte_bilden(d, rng)
    geb = gw[gw['gemeinde'] == nm].reset_index(drop=True)
    ort = setzen(hh, geb, rng) if len(geb) else np.full(len(hh), -1)
    # Anstaltsbewohner (Heime, Studentenheime): dorthin, wo das Raster nach den Haushalten noch Einwohner erwartet
    # (Restbedarf je Gebäude); bleibt keiner, in die Gebäude mit den meisten Einwohnern
    platz = np.full(len(anstalt), -1, dtype=np.int64)
    if len(geb) and anstalt:
        gesetzt = pd.Series([n for (_, n), o in zip(hh, ort) if o >= 0], index=[o for o in ort if o >= 0], dtype=float).groupby(level=0).sum()
        rest = (geb.set_index('id')['einwohner'] - gesetzt.reindex(geb['id']).fillna(0).to_numpy()).clip(lower=0).astype(int)
        liste = np.repeat(rest.index.to_numpy(), rest.to_numpy())
        rng.shuffle(liste)
        k = min(len(liste), len(anstalt)); platz[:k] = liste[:k]
        if k < len(anstalt):
            gross = geb.sort_values('einwohner', ascending=False)['id'].to_numpy()[:max(1, len(geb) // 50)]
            platz[k:] = rng.choice(gross, len(anstalt) - k)
    # Zellsummen angleichen (Haushalte und Anstaltsbewohner gemeinsam)
    einheiten = np.concatenate([np.asarray(ort, dtype=np.int64), platz])
    groessen_e = [n for _, n in hh] + [1] * len(anstalt)
    privat_e = [True] * len(hh) + [False] * len(anstalt)
    einheiten = ausgleichen(groessen_e, einheiten, privat_e, geb, rng)
    ort, platz = einheiten[:len(hh)], einheiten[len(hh):]
    for i, (t, n) in enumerate(hh): HH.append((hid + i, nm, int(ort[i]), t, n))
    for h, a, sx, rolle in pers: PERS.append((hid + h, int(ort[h]), a, sx, rolle))
    basis = hid + len(hh)
    for k, (a, sx) in enumerate(anstalt):
        HH.append((basis + k, nm, int(platz[k]), 'anstalt', 1)); PERS.append((basis + k, int(platz[k]), a, sx, 'anstalt'))
    hid = basis + len(anstalt)
    # Prüfung
    ziel = pool.start.astype(float); ist = np.zeros_like(ziel)
    for _, a, sx, _ in pers: ist[sx - 1, a] += 1
    for a, sx in anstalt: ist[sx - 1, a] += 1
    gr_ziel = hm.sum(1); gr_ist = np.bincount([min(n, 6) - 1 for _, n in hh], minlength=6)
    eg = geb.set_index('id')['einwohner']
    pg = pd.Series([n for (_, n), o in zip(hh, ort) if o >= 0] + [1] * int((platz >= 0).sum()),
                   index=[o for o in ort if o >= 0] + [int(x) for x in platz if x >= 0], dtype=float).groupby(level=0).sum()
    abw_geb = float((pg.reindex(eg.index).fillna(0) - eg).abs().sum() / max(eg.sum(), 1))
    pr['gemeinden'][nm] = {
        'personen': len(pers) + len(anstalt), 'ziel': int(ziel.sum()), 'anstalt': len(anstalt), 'haushalte': len(hh), 'haushalte_ziel': int(gr_ziel.sum()),
        'alter_geschlecht_abweichung': round(float(np.abs(ist - ziel).sum() / 2 / max(ziel.sum(), 1)), 4),
        'alter_5j_abweichung': round(float(np.abs(ist.sum(0).reshape(-1)[:100].reshape(20, 5).sum(1) - ziel.sum(0)[:100].reshape(20, 5).sum(1)).sum() / 2 / max(ziel.sum(), 1)), 4),
        'groessen_abweichung': round(float(np.abs(gr_ist - gr_ziel).sum() / 2 / max(gr_ziel.sum(), 1)), 4),
        'personen_je_gebaeude_abweichung': round(abw_geb, 4), 'ohne_gebaeude': int((ort < 0).sum()), 'ziehungen_ausserhalb_bereich': pool.verschoben}

h = pd.DataFrame(HH, columns=['id', 'gemeinde', 'gebaeude', 'typ', 'groesse'])
p = pd.DataFrame(PERS, columns=['haushalt', 'gebaeude', 'alter', 'geschlecht', 'rolle'])
p.insert(0, 'id', np.arange(len(p), dtype=np.int64))
h = h.astype({'id': 'int64', 'gebaeude': 'int64', 'groesse': 'int16'})
p = p.astype({'haushalt': 'int64', 'gebaeude': 'int64', 'alter': 'int8', 'geschlecht': 'int8'})
h.to_parquet(P.daten('haushalte.parquet'), compression='zstd', index=False)
p.to_parquet(P.daten('personen.parquet'), compression='zstd', index=False)
# Abnahme Phase B: Personen je 100-m-Zelle gegen das amtliche Raster
zr = pd.read_parquet(P.daten('bevoelkerung_raster.parquet'), columns=['n', 'e', 'einwohner'])
zs = p[p['gebaeude'] >= 0].merge(gw[['id', 'zelle_n', 'zelle_e']], left_on='gebaeude', right_on='id').groupby(['zelle_n', 'zelle_e']).size()
zv = zr.set_index(['n', 'e'])['einwohner']
alle = zv.index.union(zs.index)
pr['zellen_abweichung'] = round(float((zs.reindex(alle, fill_value=0) - zv.reindex(alle, fill_value=0)).abs().sum() / 2 / max(zv.sum(), 1)), 4)
g_ = pr['gemeinden']
gew = lambda k: round(sum(v[k] * v['ziel'] for v in g_.values()) / max(sum(v['ziel'] for v in g_.values()), 1), 4)
pr.update({'personen': len(p), 'haushalte': int((h['typ'] != 'anstalt').sum()), 'anstalt': int((h['typ'] == 'anstalt').sum()),
           'alter_geschlecht_abweichung': gew('alter_geschlecht_abweichung'), 'alter_5j_abweichung': gew('alter_5j_abweichung'),
           'groessen_abweichung': gew('groessen_abweichung'), 'personen_je_gebaeude_abweichung': gew('personen_je_gebaeude_abweichung'),
           'typen': h['typ'].value_counts().to_dict(), 'seed': S['seed']})
pr['typ_lage_quelle'] = {k: int(v) for k, v in TYP_QUELLE.items()}
json.dump(pr, open(P.daten('synthese_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['personen']} Personen in {pr['haushalte']} Haushalten (+{pr['anstalt']} in Anstalten) | Abweichung Alter×Geschlecht "
      f"{100 * pr['alter_geschlecht_abweichung']:.2f} %, 5-Jahres-Gruppen {100 * pr['alter_5j_abweichung']:.2f} %, Haushaltsgrößen "
      f"{100 * pr['groessen_abweichung']:.2f} %, Personen je Gebäude {100 * pr['personen_je_gebaeude_abweichung']:.1f} %, je 100-m-Zelle "
      f"{100 * pr['zellen_abweichung']:.2f} %")
