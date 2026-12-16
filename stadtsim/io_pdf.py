"""Input-Output-Tabelle aus der Publikation von Statistik Austria lesen (PDF, Tabelle 4: Herstellungspreise, inländische
Produktion und Importe, Güter × Güter, Mio. Euro).

Die Excel-Fassung ist kostenpflichtig, die PDF-Publikation frei. Die Zahlen stehen im PDF als Text; Tausender sind durch
ein schmales Leerzeichen getrennt („1 589“). Spalten werden deshalb über die Lage der Wörter erkannt: die rechte Kante einer
Zahl liegt 17,6 pt rechts der Mitte ihres Spaltenkopfs (Güterspalten) bzw. an den gemeinsamen rechten Kanten der Zahlen
(Endnachfrage). Jede Spalte wird gegen die Zeile „Summe“ geprüft.
"""
import re
import numpy as np, pandas as pd

CODE = re.compile(r'^(\d\d(?:[–-]\d\d)?)$')
NUM = re.compile(r'^[−\-]?\d+(?:,\d+)?$|^-$|^−$')
# Endnachfrage: Spaltennamen je Seitenpaar (Tabelle 4 der Publikation 2021, Seiten ab 0 gezählt)
END = [['Konsum private Haushalte', 'Konsum Staat', 'Konsum private Organisationen'],
       ['Wohnbauten', 'Sonstige Bauten', 'Ausrüstungen', 'Fahrzeuge', 'Übrige Anlagen'],
       ['Nettozugang an Wertsachen', 'Lagerveränderungen', 'Exporte', 'davon EU', 'Endnachfrage insgesamt', 'Gesamtverwendung']]


def _zahl(s):
    s = s.replace('−', '-')
    return 0.0 if s in ('-', '') else float(s.replace(',', '.'))


def _zeilen(p):
    """Zeilen einer Seite: [Beschriftung, [(rechte Kante, Wert)]]; Folgezeilen (eingerückt) gehören zur Zeile davor."""
    ws = [w for w in p.extract_words() if w['top'] < p.height - 60 and not w['text'].startswith('Q:')]
    nach_y = {}
    for w in ws: nach_y.setdefault(round(w['top']), []).append(w)
    gruppen = []
    for y in sorted(nach_y):
        if gruppen and y - gruppen[-1][0] <= 2: gruppen[-1][1].extend(nach_y[y])
        else: gruppen.append([y, list(nach_y[y])])
    rows, aktuell = [], None
    for _, ww in gruppen:
        ww.sort(key=lambda w: w['x0'])
        i = len(ww)
        while i > 0 and NUM.match(ww[i - 1]['text']) and ww[i - 1]['x0'] > 240: i -= 1
        label = ' '.join(w['text'] for w in ww[:i])
        zahlen = []
        for w in ww[i:]:   # Tausendergruppen (Abstand < 3,5 pt) zusammenfügen
            if zahlen and w['x0'] - zahlen[-1][1] < 3.5 and w['text'] not in ('-', '−') and zahlen[-1][2] != '-':
                zahlen[-1] = (zahlen[-1][0], w['x1'], zahlen[-1][2] + w['text'])
            else:
                zahlen.append((w['x0'], w['x1'], w['text']))
        if ww and ww[0]['x0'] < 80 and label:
            aktuell = [label, []]; rows.append(aktuell)
        elif aktuell is not None and label:
            aktuell[0] += ' ' + label
        if aktuell is not None:
            aktuell[1].extend((z[1], _zahl(z[2])) for z in zahlen)
    return rows


def _koepfe(p):
    ws = p.extract_words()
    k = next(w for w in ws if w['text'].startswith('Wertsch'))
    kopf = sorted((w for w in ws if k['top'] - 30 < w['top'] <= k['top'] + 8 and w['x0'] > 240), key=lambda w: w['x0'])
    # Gütercodes; auf der letzten Seite steht rechts die Spalte „Summe“ (Zeilensumme der Vorleistungen)
    return [((w['x0'] + w['x1']) / 2, w['text']) for w in kopf if CODE.match(w['text']) or w['text'] == 'Summe']


def _block(pdf, seiten, namen=None):
    alle = []
    for s in seiten: alle += _zeilen(pdf.pages[s])
    if namen:   # Endnachfrage: Anker = gemeinsame rechte Kanten der Zahlen
        kanten = sorted(x for _, v in alle for x, _ in v)
        cl = []
        for x in kanten:
            if cl and x - cl[-1][-1] <= 4: cl[-1].append(x)
            else: cl.append([x])
        anker = [float(np.median(c)) for c in cl if len(c) >= 20]
        if len(anker) != len(namen): raise ValueError(f'Seiten {seiten}: {len(anker)} Spalten statt {len(namen)}')
        spalten = namen
    else:
        kk = _koepfe(pdf.pages[seiten[0]])
        anker = [m + 17.6 for m, _ in kk]; spalten = [t.replace('–', '-') for _, t in kk]
    out = {}
    for lab, v in alle:
        if not v: continue
        r = [np.nan] * len(anker)
        for x, z in v: r[int(np.argmin([abs(x - a) for a in anker]))] = z
        out[lab] = r
    df = pd.DataFrame(out, index=spalten).T
    df.index = [zeilen_code(i) for i in df.index]
    return df.groupby(level=0, sort=False).sum(min_count=1)


WERTZEILEN = ['Summe Intermediärverbrauch / Endnachfrage', 'Gütersteuern minus Gütersubventionen', 'Arbeitnehmerentgelt',
              'Sonstige Produktionsabgaben, netto', 'Abschreibungen', 'Betriebsüberschuss, netto', 'Summe Wertschöpfung zu Herstellungspreisen',
              'Produktionswert zu Herstellungspreisen', 'Importe gleichartiger Güter', 'Aufkommen nach Gütern', 'Beschäftigungsverhältnisse',
              'Vollzeitäquivalente', 'Summe']


def zeilen_code(label):
    c = label.split(' ')[0]
    if CODE.match(c): return c.replace('–', '-')
    return next((w for w in WERTZEILEN if label.startswith(w)), label)


def lesen(pfad, start=167):
    """Tabelle 4 ab Seite `start` (0-basiert): DataFrame Zeilen (Gütercodes und Wertschöpfungszeilen) × Spalten (Gütercodes und
    Endnachfrage), Mio. Euro. Gibt außerdem die größte Abweichung der Spaltensummen von der Zeile Summe zurück."""
    import pdfplumber
    pdf = pdfplumber.open(pfad)
    teile, s, e = [], start, 0
    while True:
        text = pdf.pages[s].extract_text() or ''
        if 'Tabelle 4' not in text: break
        if 'Wertschöpfungskomponenten' in text and re.search(r'Wertschöpfungskomponenten (\d\d)', text):
            teile.append(_block(pdf, [s, s + 1]))
        else:
            teile.append(_block(pdf, [s, s + 1], END[e])); e += 1
        s += 2
        if e == len(END): break
    df = pd.concat(teile, axis=1)
    df = df.loc[[i for i in df.index if re.match(r'^\d\d(-\d\d)?$', i) or i in WERTZEILEN]].fillna(0.0)
    gueter = [i for i in df.index if CODE.match(i.replace('-', '–')) or re.match(r'^\d\d(-\d\d)?$', i)]
    abw = (df.loc[gueter].sum() - df.loc['Summe']).abs()
    return df, gueter, abw
