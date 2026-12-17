"""Wirtschaftskreislauf (Phase E): Konsum der Haushalte und Gäste, Bilanz je Betrieb, regionale Lieferketten, Gemeinden.

Aufruf: python -m stadtsim.schritte.wirtschaft <stadt>   ->  daten/betriebe_bilanz.parquet, daten/wirtschaft.json

Jahreswerte in Euro. Quellen (Österreich, Statistik Austria, OGD bzw. Publikation): Input-Output-Tabelle 2021, VGR Produktion
und Wertschöpfung je ÖNACE-Abteilung (jüngstes Jahr), Konsumausgaben der Haushalte nach 48 Verwendungszwecken,
Beschäftigungsverhältnisse je Branche, Gemeindefinanzen. Deutschland: noch keine eigenen Daten, die österreichischen
Kennzahlen werden übertragen (Stufe C, ausgewiesen).

1. Branchenkennzahlen (A*10): Produktionswert je Arbeitsplatz (VGR / Beschäftigungsverhältnisse), Anteile von Vorleistungen
   nach liefernder Branche, Arbeitnehmerentgelt, Abschreibungen und Abgaben am Produktionswert (Input-Output-Tabelle).
2. Konsum: Ausgaben je Kopf und Zweck × Bewohner, dazu Umlandbewohner (nach ihren Besuchen im Gebiet) und Gäste
   (Nächtigungen, Tagesgäste). Je Zweck an die verkaufenden Betriebe, verteilt nach den simulierten Besuchen der Tagespläne.
   Den Umsatz bestimmt der Konsum nur bei Betriebsarten mit überwiegend privater Kundschaft ([konsum].konsumgetrieben).
3. Bilanz je Betrieb: Umsatz (netto); im Handel Wareneinsatz = Umsatz × (1 − Spanne); Produktionswert; Vorleistungen nach
   der Input-Output-Tabelle (davon Miete und Grundstücksdienste = Branche L); Personal = Arbeitsplätze × Entgelt je
   Arbeitsplatz der Branche; Abschreibungen; Abgaben; Überschuss. Betriebe ohne Konsumzuordnung: Produktionswert je
   Arbeitsplatz der Branche (von oben).
4. Lieferketten: regionaler Anteil der Vorleistungen je liefernder Branche nach FLQ (Flegg und Webber 1997); daraus
   Lieferungen zwischen den Branchen im Gebiet und der Absatz jedes Betriebs an andere Betriebe im Gebiet.
5. Gemeinden: Bruttolohnsumme und Kommunalsteuer (3 %) aus den Betrieben; amtliche Finanzdaten zum Vergleich.
"""
import json, re, tomllib
from pathlib import Path
import numpy as np, pandas as pd
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
CODE = Path(__file__).resolve().parent.parent
W = tomllib.load(open(CODE / 'vorgaben' / 'wirtschaft.toml', 'rb'))
NAT = STAEDTE / '_national' / 'AT'
BRANCHEN = ['A', 'B-E', 'F', 'G-I', 'J', 'K', 'L', 'M-N', 'O-Q', 'R-U']
uebertragen = P.cfg.get('land') != 'AT'


def a10(code):
    a = int(str(code)[:2])
    for grenze, b in ((3, 'A'), (39, 'B-E'), (43, 'F'), (56, 'G-I'), (63, 'J'), (66, 'K'), (68, 'L'), (82, 'M-N'), (88, 'O-Q')):
        if a <= grenze: return b
    return 'R-U'


# --- 1. Kennzahlen je Branche (A*10) und je Abteilung (Gut der Input-Output-Tabelle) -------------------------------------
io = pd.read_parquet(NAT / 'io_tabelle.parquet').set_index('zeile')
gueter = [c for c in io.columns if re.match(r'^\d\d(-\d\d)?$', c)]
zu = {g: a10(g) for g in gueter}
Zg = io.loc[gueter, gueter].groupby(zu).sum().reindex(BRANCHEN)          # liefernde Branche × kaufendes Gut, Mio
vgr = pd.read_parquet(NAT / 'vgr_branchen.parquet')
jahr = int(vgr['jahr'].max())
_br = pd.read_parquet(NAT / 'branchen.parquet').set_index('branche')
jobs_at = _br['jobs'].reindex(BRANCHEN)
jobs_wachstum = (_br['jobs'] / _br['jobs_2021']).to_dict() if 'jobs_2021' in _br else {}


def spanne_von(code):
    a, b_ = (code.split('-') + [code])[:2]
    return int(a), int(b_)


def vgr_wachstum(code):
    """Nominales Wachstum des Produktionswerts 2021 -> jüngstes Jahr für ein Gut (über die VGR-Abteilung, die es enthält)."""
    lo, hi = spanne_von(code)
    for _, r in vgr[vgr['jahr'] == jahr].iterrows():
        a, b_ = spanne_von(r['abteilung'])
        if a <= lo and hi <= b_:
            alt = vgr[(vgr['jahr'] == 2021) & (vgr['abteilung'] == r['abteilung'])]['produktion_mio']
            return float(r['produktion_mio'] / alt.iloc[0]) if len(alt) and alt.iloc[0] > 0 else 1.0
    return 1.0


# Kennzahlen je Beschäftigtem: Leistungs- und Strukturstatistik 2024 (LSE, Stufe B) für die Abteilungen der Marktwirtschaft
# (05–82, 95); für die übrigen (Land- und Forstwirtschaft, Finanzwesen, öffentliche Verwaltung, Bildung, Gesundheit, Kultur)
# die Input-Output-Tabelle 2021, je Beschäftigtem fortgeschrieben mit der VGR (Produktionswert der Abteilung und
# Arbeitsplätze der Branche, beide 2021 -> jüngstes Jahr). Bis Dezember 2026 wurde das Wachstum des Produktionswerts durch
# die IO-Beschäftigten geteilt (andere Abgrenzung als die VGR-Arbeitsplätze); das hat Löhne und Produktionswerte in Tourismus
# und Bildung um 50–100 % überschätzt (Stichprobe Hotels, Universität).
lse = pd.read_parquet(NAT / 'lse_abteilungen.parquet') if (NAT / 'lse_abteilungen.parquet').exists() else None
lse2 = lse[lse['stufe'] == 2].set_index('code') if lse is not None else pd.DataFrame()


def lse_zeilen(gut):
    """LSE-Zeilen eines Guts, nur für die Marktwirtschaft (Abteilungen 05–82 und 95): in Bildung, Gesundheit und Sozialwesen
    enthält die LSE nur private Anbieter."""
    lo, hi = spanne_von(gut)
    if not (5 <= lo and hi <= 82) and gut != '95': return None
    codes = [f'{i:02d}' for i in range(lo, hi + 1)]
    z = lse2.reindex([c for c in codes if c in lse2.index])
    return z if len(z) and z['beschaeftigte'].sum() > 0 and len(z) == len(codes) else None




def _kz_gut(g, branche):
    """Kennzahlen eines Guts je Beschäftigtem: LSE 2024 (Marktwirtschaft) oder IO 2021 fortgeschrieben mit der VGR."""
    z = lse_zeilen(g)
    if z is not None:
        b_ = z['beschaeftigte'].sum(); pw_ = z['produktionswert'].sum()
        return {'pw': pw_ / b_, 'umsatz': z['umsatz'].sum() / b_, 'entgelt': z['personalaufwand'].sum() / b_,
                'vq': max(0.0, (pw_ - z['bws'].sum()) / pw_), 'lse': True, 'name': '; '.join(z['name'].astype(str))}
    pw21 = io.loc['Produktionswert zu Herstellungspreisen', g]; bv21 = io.loc['Beschäftigungsverhältnisse', g]
    f = vgr_wachstum(g) / jobs_wachstum.get(branche, 1.0)
    return {'pw': pw21 * 1e6 / bv21 * f, 'umsatz': pw21 * 1e6 / bv21 * f, 'entgelt': io.loc['Arbeitnehmerentgelt', g] * 1e6 / bv21 * f,
            'vq': None, 'lse': False, 'f': f, 'name': ''}


def kennzahlen(spalten, branche):
    """Kennzahlen einer Gruppe von Gütern (Spalten der IO-Tabelle) je Beschäftigtem, gemittelt nach den Beschäftigten der
    Güter (IO 2021); Struktur der Vorleistungen aus der IO-Tabelle, ihr Niveau aus der LSE, wo vorhanden."""
    spalten = [g for g in spalten if io.loc['Beschäftigungsverhältnisse', g] > 0]
    pw21 = io.loc['Produktionswert zu Herstellungspreisen', spalten].sum()
    z = lambda n: io.loc[n, spalten].sum() / pw21
    koeff = Zg[spalten].sum(axis=1) / pw21
    steuern = z('Gütersteuern minus Gütersubventionen')
    teile = {g: _kz_gut(g, branche) for g in spalten}
    gew = pd.Series({g: io.loc['Beschäftigungsverhältnisse', g] for g in spalten}); gew /= gew.sum()
    mittel = lambda k: float(sum(gew[g] * teile[g][k] for g in spalten))
    pw_job = mittel('pw')
    io_vq = float(koeff.sum() + steuern)
    vq = sum(gew[g] * teile[g]['pw'] * (teile[g]['vq'] if teile[g]['vq'] is not None else io_vq) for g in spalten) / pw_job
    if koeff.sum() > 0: koeff = koeff * max(vq - steuern, 0.0) / koeff.sum()
    n_lse = sum(teile[g]['lse'] for g in spalten)
    quelle = ('LSE 2024' if n_lse == len(spalten) else
              'IO 2021, fortgeschrieben mit VGR' + (f" (je Beschäftigtem × {teile[spalten[0]]['f']:.3f})" if len(spalten) == 1 else '') if n_lse == 0 else
              f'LSE 2024 ({n_lse} von {len(spalten)} Abteilungen), sonst IO 2021 fortgeschrieben mit VGR')
    return {'pw_je_job': pw_job, 'umsatz_je_job': mittel('umsatz'), 'entgelt_je_job': mittel('entgelt'), 'koeff': koeff, 'steuern': steuern,
            'abgaben': max(z('Sonstige Produktionsabgaben, netto'), W['bilanz']['abgaben_min']), 'abschreibungen': z('Abschreibungen'),
            'quelle': quelle, 'name': teile[spalten[0]]['name'][:80] if len(spalten) == 1 else ''}


KZ = {x: kennzahlen([g for g in gueter if zu[g] == x], x) for x in BRANCHEN}
pw_je_job = pd.Series({x: KZ[x]['pw_je_job'] for x in BRANCHEN}); entgelt_je_job = pd.Series({x: KZ[x]['entgelt_je_job'] for x in BRANCHEN})
koeff = pd.DataFrame({x: KZ[x]['koeff'] for x in BRANCHEN})            # liefernd × kaufend
quote = pd.DataFrame({k: {x: KZ[x][k] for x in BRANCHEN} for k in ('steuern', 'abgaben', 'abschreibungen')})

# --- 2. Konsum ------------------------------------------------------------------------------------------------------------
b = pd.read_parquet(P.daten('betriebe.parquet'))
b = b[b['arbeitsplaetze'] > 0].reset_index(drop=True) if 'arbeitsplaetze' in b else b
pe = pd.read_parquet(P.daten('personen.parquet'), columns=['id'])
pl_alle = pd.read_parquet(P.daten('plaene.parquet'), columns=['person', 'aktivitaet', 'ort', 'ort_id'])
bewohner = pl_alle['person'].isin(pe['id']).to_numpy()
pl = pl_alle[bewohner]
# Besuche aller Personen im Gebiet (Bewohner und Einpendler) bestimmen die Verteilung auf die Betriebe
besuche = pl_alle[(pl_alle['ort'] == 'betrieb') & pl_alle['aktivitaet'].isin(['E', 'R', 'F'])].groupby('ort_id').size()
bes_ein = pl_alle[~bewohner & (pl_alle['ort'] == 'betrieb')].groupby('aktivitaet').size()
b['besuche'] = b['id'].map(besuche).fillna(0).to_numpy()
einkauf = pl[pl['aktivitaet'] == 'E']
lokal_plaene = float((einkauf['ort'] != 'aussen').mean()) if len(einkauf) else 1.0
einwohner = len(pe)
ew_at = pd.read_parquet(NAT / 'alter_geschlecht.parquet', columns=['n'])['n'].sum()
ko = pd.read_parquet(NAT / 'konsum_coicop.parquet')
je_kopf = dict(zip(ko['gruppe'], ko['mio'] * 1e6 / ew_at))
# Inlandskonzept -> Bewohner: Ausgaben gebietsfremder Gäste (Gruppe 47) je Zweck abziehen (sie kommen über die Gäste dazu)
ausland = float(ko.loc[ko['gruppe'] == 47, 'mio'].sum()) * 1e6
for g_, anteil in W['konsum'].get('gebietsfremd', {}).items():
    je_kopf[int(g_)] = max(0.0, je_kopf.get(int(g_), 0.0) - ausland * anteil / ew_at)
K = W['konsum']
gruppen_typ = {k: v for k, v in K.items() if isinstance(v, list) and k.isupper()}
# Händler und Vermittler: Abteilungen 45, 47 und 79 (nur bei ihnen ist ein Teil des Umsatzes Wareneinsatz bzw. Reiseleistung)
HAENDLER = set(sum((gruppen_typ.get(x, [x]) for c in ('45', '47', '79') for x in K['abteilung'].get(c, [])), []))


def ziele(ziel):
    """Indizes der Betriebe einer Zuordnung (Liste von Arten, Gruppenname oder branche:X)."""
    if isinstance(ziel, str) and ziel.startswith('branche:'):
        return np.flatnonzero(b['branche'].to_numpy() == ziel[8:]), True
    arten = gruppen_typ.get(ziel, ziel) if isinstance(ziel, str) else ziel
    return np.flatnonzero(b['typ'].isin(arten).to_numpy()), False


def verteilen(idx, betrag, nach_jobs):
    """Betrag auf Betriebe verteilen: nach Besuchen + Grundgewicht je Arbeitsplatz (bzw. nur nach Arbeitsplätzen)."""
    if not len(idx) or betrag <= 0: return np.zeros(len(b))
    ap = b['arbeitsplaetze'].to_numpy(float)[idx]
    if nach_jobs:
        w = ap
    else:
        v = b['besuche'].to_numpy(float)[idx]
        w = v + W['konsum']['verteilung']['grundgewicht'] * (v.sum() / max(ap.sum(), 1)) * ap
    if w.sum() <= 0: w = ap
    out = np.zeros(len(b)); out[idx] = betrag * w / w.sum()
    return out


# Umland: Besuche der Umlandbewohner im Gebiet je Zweck im Verhältnis zu den Besuchen der Bewohner
um = P.json('daten', 'umland_pruefung.json') if P.daten('umland_pruefung.json').exists() else {}
U = tomllib.load(open(CODE / 'vorgaben' / 'verkehr.toml', 'rb'))['umland']
bes_bew = pl[(pl['ort'] == 'betrieb')].groupby('aktivitaet').size()
faktor_umland = {}
for z in ('E', 'R', 'F'):   # Umlandbewohner (Regionalverkehr) und Einpendler (ihre Besuche in den Tagesplänen)
    w_um = um.get('zwecke', {}).get(z, {}).get('wege_ins_gebiet_pkw', 0) / U['pkw_anteil']
    faktor_umland[z] = (w_um + bes_ein.get(z, 0)) / max(bes_bew.get(z, 0), 1)
zweck_gruppe = {1: 'E', 2: 'E', 3: 'E', 4: 'E', 6: 'E', 7: 'E', 11: 'E', 12: 'E', 13: 'E', 14: 'E', 15: 'E', 16: 'E', 17: 'E', 24: 'E', 27: 'E',
                28: 'E', 29: 'E', 31: 'E', 33: 'E', 44: 'E', 18: 'R', 21: 'R', 42: 'R', 43: 'R', 46: 'R', 30: 'F', 32: 'F', 39: 'F'}

umsatz_k = np.zeros(len(b)); spanne = np.zeros(len(b)); spanne_w = np.zeros(len(b)); umsatz_gaeste = np.zeros(len(b))
konsum_zeilen, abfluss = [], 0.0
for g_str, (ziel, mwst, sp, lokal) in K['zuordnung'].items():
    g = int(g_str)
    if g in K['ausgenommen']: continue
    brutto = je_kopf.get(g, 0.0) * einwohner
    lok = lokal_plaene if lokal == 'plaene' else float(lokal)
    um_fak = faktor_umland.get(zweck_gruppe.get(g, ''), 0.0)
    im_gebiet = brutto * lok * (1 + um_fak)
    teile = [([a.strip() for a in k.split(',')], v) for k, v in ziel.items()] if isinstance(ziel, dict) else [(ziel, 1.0)]
    netto = im_gebiet / (1 + mwst); idx_alle = []
    for z_, anteil in teile:
        idx, nach_jobs = ziele(z_)
        if not len(idx): abfluss += brutto * lok * anteil; continue
        idx_alle += list(idx)
        zu_b = verteilen(idx, netto * anteil, nach_jobs)
        umsatz_k += zu_b; spanne_w += zu_b * sp * b['typ'].isin(HAENDLER).to_numpy()
    abfluss += brutto * (1 - lok)
    idx = np.unique(idx_alle)
    konsum_zeilen.append({'gruppe': g, 'name': ko.set_index('gruppe')['name'].get(g, ''), 'bewohner_brutto': round(brutto),
                          'lokal': round(lok, 3), 'umland_faktor': round(um_fak, 3), 'umsatz_netto_gebiet': round(netto), 'betriebe': int(len(idx))})

# Gäste: Übernachtungsgäste und Tagesgäste (Mengen aus tourismus.toml, Ausgaben je Nacht bzw. Besuch Stufe L/S)
gaeste = {}
if P.pfad('tourismus.toml').exists():
    TZ = tomllib.load(open(P.pfad('tourismus.toml'), 'rb'))
    T = tomllib.load(open(CODE / 'vorgaben' / 'verkehr.toml', 'rb'))['touristen']
    G = W['gaeste']
    tag = TZ['ankuenfte'] * T['tagesgaeste_je_ankunft']
    for menge, je, aufteilung in ((TZ['naechtigungen'], G['je_naechtigung_eur'], G['aufteilung']), (tag, G['je_tagesgast_eur'], G['aufteilung_tagesgast'])):
        for ziel, anteil in aufteilung.items():
            idx, nach_jobs = ziele(ziel)
            netto = menge * je * anteil / 1.12
            zu_b = verteilen(idx, netto, nach_jobs)
            umsatz_k += zu_b; umsatz_gaeste += zu_b; spanne_w += zu_b * 0.35 * b['typ'].isin(HAENDLER).to_numpy()
    # Beherbergung: Nächtigungen × Umsatz je gewerblicher Nächtigung (LSE 2024 / Tourismusstatistik), verteilt nach Zimmern
    lse55 = lse2.loc['55'] if '55' in lse2.index else None
    nae = pd.read_parquet(NAT / 'naechtigungen.parquet').set_index('art')['naechtigungen'] if (NAT / 'naechtigungen.parquet').exists() else None
    je_nacht_beh = float(lse55['umsatz'] / nae['gewerblich']) if lse55 is not None and nae is not None else 100.0
    idx, _ = ziele('BEHERBERGUNG')
    if len(idx):
        zi = b['zimmer'].to_numpy(float)[idx] if 'zimmer' in b else np.zeros(len(idx))
        w = np.where(zi > 0, zi, b['arbeitsplaetze'].to_numpy(float)[idx] / 0.35)
        zu_b = np.zeros(len(b)); zu_b[idx] = TZ['naechtigungen'] * je_nacht_beh * w / w.sum()
        umsatz_k += zu_b; umsatz_gaeste += zu_b
    gaeste = {'naechtigungen': TZ['naechtigungen'], 'tagesgaeste': round(tag), 'beherbergung_je_naechtigung_netto': round(je_nacht_beh, 1),
              'beherbergung_umsatz': round(TZ['naechtigungen'] * je_nacht_beh),
              'ausgaben_brutto': round(TZ['naechtigungen'] * G['je_naechtigung_eur'] + tag * G['je_tagesgast_eur'])}
spanne = np.where(umsatz_k > 0, spanne_w / np.maximum(umsatz_k, 1e-9), 0.0)

# --- 3. Bilanz je Betrieb ----------------------------------------------------------------------------------------------
br = b['branche'].to_numpy(); ap = b['arbeitsplaetze'].to_numpy(float)
# Kennzahlen je Betrieb: Abteilung bei den konsumgetriebenen Arten, sonst Branche
abt = np.full(len(b), '', dtype=object)
for code, arten in K['abteilung'].items():
    if code in gueter:
        abt[b['typ'].isin(sum((gruppen_typ.get(x, [x]) for x in arten), [])).to_numpy()] = code
for code, arten in W.get('abteilung_typ', {}).items():
    if code in gueter:
        frei = abt == ''
        abt[frei & b['typ'].isin(sum((gruppen_typ.get(x, [x]) for x in arten), [])).to_numpy()] = code
schluessel = np.where(abt != '', abt, br)
for code in set(abt) - {''}: KZ[code] = kennzahlen([code], zu[code])
kz = lambda k: np.array([KZ[s_][k] for s_ in schluessel])
vl_vektor = np.array([KZ[s_]['koeff'].to_numpy() for s_ in schluessel])   # Betriebe × liefernde Branche
getrieben = set(sum((gruppen_typ.get(x, [x]) for x in K['konsumgetrieben']), []))
konsumbetrieb = (umsatz_k > 0) & b['typ'].isin(getrieben).to_numpy()
von_oben = kz('pw_je_job') * ap
# Betriebe außerhalb des Konsums: Umsatz und Produktionswert je Beschäftigtem ihrer Abteilung bzw. Branche; der Unterschied
# ist Wareneinsatz (Handel, Großhandel)
umsatz_oben = np.maximum(kz('umsatz_je_job') * ap, von_oben)
umsatz = np.where(konsumbetrieb, umsatz_k, umsatz_oben)
handel = konsumbetrieb & (spanne > 0)
konsumanteil = np.where(umsatz > 0, np.minimum(umsatz_k, umsatz) / np.maximum(umsatz, 1), 0)
pw = np.where(konsumbetrieb, np.where(handel, umsatz * spanne, umsatz), von_oben)
wareneinsatz = umsatz - pw
vl_quote = vl_vektor.sum(1) + kz('steuern')
vorleistungen = pw * vl_quote
miete = pw * vl_vektor[:, BRANCHEN.index('L')]
personal = ap * kz('entgelt_je_job')
abschreibungen = pw * kz('abschreibungen')
abgaben = pw * kz('abgaben')
ueberschuss = pw - vorleistungen - personal - abschreibungen - abgaben

# --- 4. Regionale Lieferketten (FLQ) -------------------------------------------------------------------------------------
jobs_reg = pd.Series(ap).groupby(br).sum().reindex(BRANCHEN).fillna(0)
lq = (jobs_reg / jobs_reg.sum()) / (jobs_at / jobs_at.sum())
lam = np.log2(1 + jobs_reg.sum() / jobs_at.sum()) ** W['lieferketten']['flq_delta']
flq = pd.DataFrame(np.outer(lq, 1 / lq.replace(0, np.nan)), index=BRANCHEN, columns=BRANCHEN) * lam
for i, x in enumerate(BRANCHEN): flq.iloc[i, i] = lq[x] * lam   # Diagonale: FLQ = LQ · λ
regional = flq.clip(upper=1).fillna(0)
nachfrage_reg = pd.DataFrame(0.0, index=BRANCHEN, columns=BRANCHEN)   # liefernd × kaufend, Euro
pw_branche = pd.Series(pw).groupby(br).sum().reindex(BRANCHEN).fillna(0)
for j in BRANCHEN:
    m = br == j
    nachfrage_reg[j] = (vl_vektor[m] * pw[m][:, None]).sum(0) * regional[j].to_numpy()
# Absatz an Betriebe im Gebiet: lokale Nachfrage je liefernder Branche anteilig nach Produktionswert der Lieferanten
absatz_reg = np.zeros(len(b))
for i in BRANCHEN:
    m = br == i
    if m.any() and pw[m].sum() > 0: absatz_reg[m] = nachfrage_reg.loc[i].sum() * pw[m] / pw[m].sum()
vl_regional = pw * (vl_vektor * regional.loc[:, br].T.to_numpy()).sum(1)
# Güterströme (für den Lkw-Lieferverkehr): Wareneingang = Vorleistungen aus Landwirtschaft und Industrie (A, B-E) und der
# Wareneinsatz des Handels; davon aus dem Gebiet nach FLQ; Warenausgang = Produktion der Betriebe in A und B-E
gi = [BRANCHEN.index('A'), BRANCHEN.index('B-E')]
r_gueter = regional.loc[['A', 'B-E'], br].T.to_numpy()
gueter_ein = pw * vl_vektor[:, gi].sum(1) + wareneinsatz
gueter_ein_regional = pw * (vl_vektor[:, gi] * r_gueter).sum(1) + wareneinsatz * r_gueter[:, 1]
produzent = np.isin(br, ['A', 'B-E'])
gueter_aus = np.where(produzent, pw, 0.0)
gueter_aus_regional = np.where(produzent, absatz_reg, 0.0)
# Großhandel und Handel beziehen Waren für den Wareneinsatz auch von Produzenten im Gebiet: ihr Anteil an deren Absatz
lokal_bedarf = gueter_ein_regional.sum(); lokal_angebot = gueter_aus_regional.sum()
if lokal_angebot > 0: gueter_aus_regional = gueter_aus_regional * lokal_bedarf / lokal_angebot   # Angebot = Nachfrage im Gebiet
gueter_aus_regional = np.minimum(gueter_aus_regional, gueter_aus)

bil = pd.DataFrame({'id': b['id'], 'abteilung': abt.astype(str), 'umsatz': umsatz.round(), 'umsatz_konsum': umsatz_k.round(), 'wareneinsatz': wareneinsatz.round(),
                    'produktionswert': pw.round(), 'vorleistungen': vorleistungen.round(), 'davon_miete': miete.round(),
                    'vorleistungen_regional': vl_regional.round(), 'personal': personal.round(), 'abschreibungen': abschreibungen.round(),
                    'abgaben': abgaben.round(), 'ueberschuss': ueberschuss.round(), 'absatz_betriebe_gebiet': absatz_reg.round(),
                    'gueter_ein': gueter_ein.round(), 'gueter_ein_regional': gueter_ein_regional.round(), 'gueter_aus': gueter_aus.round(),
                    'gueter_aus_regional': gueter_aus_regional.round(),
                    'kunden_tag': b['besuche'].astype(np.int32), 'konsumanteil': konsumanteil.round(3), 'quelle_umsatz': np.where(konsumbetrieb, 'konsum', 'branche'),
                    'kz': schluessel.astype(str), 'umsatz_gaeste': np.where(konsumbetrieb, umsatz_gaeste, 0).round()})
bil.to_parquet(P.daten('betriebe_bilanz.parquet'), index=False)

# --- 5. Gemeinden ----------------------------------------------------------------------------------------------------------
G = W['gemeinden']
lohnsumme = ap * kz('entgelt_je_job') / (1 + W['bilanz']['arbeitgeber_satz'])
pflichtig = ~b['typ'].isin(G['befreit']).to_numpy()
gem = pd.DataFrame({'gemeinde': b['gemeinde'], 'lohnsumme': lohnsumme, 'ks': lohnsumme * pflichtig * G['kommunalsteuer'],
                    'umsatz': umsatz, 'jobs': ap}).groupby('gemeinde').sum()
fin = {}
if not uebertragen and (NAT / 'gemeinden_finanzen.parquet').exists():
    gf = pd.read_parquet(NAT / 'gemeinden_finanzen.parquet').set_index('gkz')
    st = P.json('daten', 'gemeinden_statistik.json') if P.daten('gemeinden_statistik.json').exists() else {}
    namen_gkz = {}
    for f in P.json('daten', 'boundaries.geojson')['features']:
        if f['properties'].get('kind') == 'gemeinde' and f['properties'].get('gkz'): namen_gkz[f['properties']['name']] = f['properties']['gkz']
    # Rückfall (Grenzen ohne Kennziffer, z. B. aus tiris): Gemeindetabelle, Name -> Kennziffer im Bundesland der Stadt
    bl = str(P.cfg.get('region', '')).split('-')[-1]
    tab = NAT / 'statistik_austria_gemtab.csv'
    if tab.exists():
        gt = pd.read_csv(tab, sep=';', dtype=str)
        gt = gt[gt['GCD'].str.startswith(bl)].sort_values('JAHR')
        for nm, k in zip(gt['GEM_NAME'], gt['GCD']): namen_gkz.setdefault(nm.strip(), k)
    for n, row in gem.iterrows():
        k = namen_gkz.get(n)
        if k in gf.index:
            r = gf.loc[k]
            fin[n] = {'gkz': k, 'einwohner': int(r['einwohner']), 'einnahmen': round(r['einnahmen_ordentlich'] + r['einnahmen_ausserordentlich']),
                      'ausgaben': round(r['ausgaben_ordentlich'] + r['ausgaben_ausserordentlich']), 'gemeindeabgaben': round(r['gemeindeabgaben']),
                      'ertragsanteile': round(r['ertragsanteile']), 'gebuehren': round(r['gebuehren']), 'schulden': round(r['schulden'])}
gemeinden = {n: {'arbeitsplaetze': int(r['jobs']), 'umsatz': round(r['umsatz']), 'lohnsumme': round(r['lohnsumme']),
                 'kommunalsteuer_simuliert': round(r['ks']), **({'amtlich': fin[n]} if n in fin else {})} for n, r in gem.iterrows()}

# --- Prüfung gegen die Gesamtrechnung --------------------------------------------------------------------------------------
pw_top = pd.Series(von_oben).groupby(br).sum().reindex(BRANCHEN).fillna(0)
pruef_branchen = {x: {'produktionswert': round(pw_branche[x]), 'von_oben': round(pw_top[x]),
                      'verhaeltnis': round(pw_branche[x] / pw_top[x], 3) if pw_top[x] else None,
                      'arbeitsplaetze': int(jobs_reg[x]), 'umsatz': round(float(umsatz[br == x].sum()))} for x in BRANCHEN}
pruef_abt = {}
for code in sorted(set(abt) - {''}):
    m = abt == code
    pruef_abt[code] = {'betriebe': int(m.sum()), 'arbeitsplaetze': int(ap[m].sum()), 'umsatz': round(float(umsatz[m].sum())),
                       'produktionswert': round(float(pw[m].sum())), 'von_oben': round(float(von_oben[m].sum())),
                       'verhaeltnis': round(float(pw[m].sum() / max(von_oben[m].sum(), 1)), 3)}
ez = b['typ'].isin(set(sum((v for v in gruppen_typ.values()), [])) - set(K['BILDUNG']) - set(K['BEHERBERGUNG'])).to_numpy()
handel_umsatz = float(umsatz[handel].sum())
pruefung = {'jahr_vgr': jahr, 'jahr_io': 2021, 'uebertragen': uebertragen,
            'branchen': pruef_branchen, 'abteilungen': pruef_abt,
            'konsumbetriebe_produktionswert_zu_von_oben': round(float(pw[konsumbetrieb].sum() / max(von_oben[konsumbetrieb].sum(), 1)), 3),
            'handel_umsatz_je_einwohner': round(handel_umsatz / einwohner),
            'konsum_bewohner_brutto': round(sum(je_kopf.get(int(g), 0) for g in K['zuordnung'] if int(g) not in K['ausgenommen']) * einwohner),
            'abfluss_bewohner': round(abfluss), 'lokal_einkauf': round(lokal_plaene, 3), 'umland_faktor': {k: round(v, 3) for k, v in faktor_umland.items()},
            'betriebe_mit_verlust': int((ueberschuss < 0).sum()), 'betriebe': int(len(b))}
out = {'jahr': jahr, 'stufe': 'C (übertragen aus Österreich)' if uebertragen else 'B/L', 'einwohner': einwohner,
       'summe': {'umsatz': round(float(umsatz.sum())), 'produktionswert': round(float(pw.sum())), 'wertschoepfung': round(float((pw - vorleistungen).sum())),
                 'personal': round(float(personal.sum())), 'ueberschuss': round(float(ueberschuss.sum())), 'vorleistungen_regional': round(float(vl_regional.sum())),
                 'vorleistungen': round(float(vorleistungen.sum()))},
       'konsum': konsum_zeilen, 'gaeste': gaeste,
       'lieferungen': {'branchen': BRANCHEN, 'matrix_eur': nachfrage_reg.round().astype(np.int64).values.tolist(),
                       'regionalquote': {j: round(float((koeff[j] * regional[j]).sum() / koeff[j].sum()), 3) for j in BRANCHEN}},
       'kennzahlen_branche': {x: {'produktionswert_je_arbeitsplatz': round(pw_je_job[x]), 'entgelt_je_arbeitsplatz': round(entgelt_je_job[x]),
                                  'vorleistungsquote': round(float(koeff[x].sum() + quote['steuern'][x]), 3)} for x in BRANCHEN},
       'kennzahlen': {k: {'name': KZ[k].get('name', ''), 'quelle': KZ[k]['quelle'], 'produktionswert_je_arbeitsplatz': round(KZ[k]['pw_je_job']),
                          'umsatz_je_arbeitsplatz': round(KZ[k]['umsatz_je_job']), 'personal_je_arbeitsplatz': round(KZ[k]['entgelt_je_job']),
                          'vorleistungsquote': round(float(KZ[k]['koeff'].sum() + KZ[k]['steuern']), 3),
                          'abschreibungsquote': round(float(KZ[k]['abschreibungen']), 3), 'abgabenquote': round(float(KZ[k]['abgaben']), 3)}
                      for k in sorted(set(schluessel))},
       'gemeinden': gemeinden, 'pruefung': pruefung}
# --- 6. Stichproben: einzelne Einrichtungen mit öffentlichen Zahlen und die Region laut LSE (nur Vergleich) ---------------
stich = []
SP = tomllib.load(open(P.pfad('stichproben.toml'), 'rb')) if P.pfad('stichproben.toml').exists() else {}
if SP:
    for f in SP.get('wirtschaft', []):
        m = b['name'].fillna('').str.contains(f['muster'], regex=True).to_numpy() & b['typ'].isin(f.get('typ', b['typ'].unique())).to_numpy()
        modell = {'standorte': int(m.sum()), 'beschaeftigte': int(ap[m].sum()), 'umsatz': round(float(umsatz[m].sum())),
                  'personal': round(float(personal[m].sum())), 'zimmer': int(b.loc[m, 'zimmer'].sum()) if 'zimmer' in b else 0}
        real = {k: f[k] for k in ('beschaeftigte', 'umsatz', 'personal', 'zimmer', 'umsatz_mindestens', 'beschaeftigte_hoechstens', 'betten') if k in f}
        verh = {k: round(modell[k] / real[k], 2) for k in ('beschaeftigte', 'umsatz', 'personal', 'zimmer') if k in real and real[k]}
        stich.append({'name': f['name'], 'modell': modell, 'real': real, 'verhaeltnis': verh, 'hinweis': f.get('hinweis', ''),
                      'quelle': f['quelle'], 'url': f.get('url', '')})
regional = {}
if not uebertragen and (NAT / 'lse_nuts3.parquet').exists() and SP.get('nuts3'):
    ln3 = pd.read_parquet(NAT / 'lse_nuts3.parquet')
    ln3 = ln3[ln3['nuts'] == SP['nuts3']].set_index('abschnitt')
    abschnitt = b['branche'].map({'A': 'A', 'B-E': 'C', 'F': 'F', 'G-I': 'G', 'J': 'J', 'K': 'K', 'L': 'L', 'M-N': 'M'})
    for x in ('C', 'F', 'G', 'I', 'J', 'M', 'N', 'Q'):
        if x not in ln3.index or not ln3.loc[x, 'beschaeftigte']: continue
        m = (abt == '55') | (abt == '56') if x == 'I' else (b['branche'].to_numpy() == {'C': 'B-E', 'F': 'F', 'G': 'G-I', 'J': 'J', 'M': 'M-N', 'N': 'M-N', 'Q': 'O-Q'}[x])
        if x == 'G': m = m & ~np.isin(abt, ['55', '56'])
        if x == 'Q': m = np.isin(abt, ['86', '87', '88'])
        if x in ('M', 'N'): continue   # im Modell nur gemeinsam (M-N)
        r = ln3.loc[x]
        regional[x] = {'name': str(r.get('region', '')), 'lse_umsatz_je_beschaeftigtem': round(float(r['umsatz'] / r['beschaeftigte'])),
                       'modell_umsatz_je_arbeitsplatz': round(float(umsatz[m].sum() / max(ap[m].sum(), 1))),
                       'lse_bruttoloehne_je_unselbstaendigem': round(float(r['bruttoloehne'] / max(r['unselbstaendig'], 1))),
                       'modell_bruttolohn_je_arbeitsplatz': round(float(personal[m].sum() / (1 + W['bilanz']['arbeitgeber_satz']) / max(ap[m].sum(), 1)))}
out['stichproben'] = stich
out['regional_lse'] = {'nuts3': SP.get('nuts3'), 'abschnitte': regional}
json.dump(out, open(P.daten('wirtschaft.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
for x in stich: print('  Stichprobe', x['name'], x['modell'], x['real'], x['verhaeltnis'])
for k, v in regional.items(): print('  LSE', k, v)
s = out['summe']
print(f"Wirtschaft {jahr}: Umsatz {s['umsatz'] / 1e9:.1f} Mrd., Produktionswert {s['produktionswert'] / 1e9:.1f} Mrd., Wertschöpfung "
      f"{s['wertschoepfung'] / 1e9:.1f} Mrd. | Konsumbetriebe Produktionswert/von oben {pruefung['konsumbetriebe_produktionswert_zu_von_oben']} | "
      f"Handelsumsatz je Einwohner {pruefung['handel_umsatz_je_einwohner']} € | {pruefung['betriebe_mit_verlust']} von {len(b)} Betrieben mit Verlust")
for x, p_ in list(pruef_branchen.items()) + list(pruef_abt.items()):
    print(f"  {x:4} Produktionswert {p_['produktionswert'] / 1e6:8.0f} Mio  von oben {p_['von_oben'] / 1e6:8.0f} Mio  ({p_['verhaeltnis']})")
