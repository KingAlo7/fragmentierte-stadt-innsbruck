"""Mittlere Stundenwerte (Werktag/Wochenende) je Zählstelle und Richtung aus den Stundendaten des Landes Tirol (XLSX).

Aufruf: python -m stadtsim.schritte.tagesgang <stadt>   (quellen.zaehl_xlsx)  ->  daten/profiles.json
"""
import openpyxl,sys,json,datetime
from stadtsim.profil import aus_argv
P=aus_argv()
IDS={s['id'] for s in P.zaehl['stelle'] if not s['id'].startswith('A')}|set(P.zaehl.get('tagesgang',{}).get('weitere_ids',[]))
wb=openpyxl.load_workbook(P.pfad(P['quellen']['zaehl_xlsx']),read_only=True); ws=wb.worksheets[0]
rows=list(ws.iter_rows(values_only=True)); h0,h1,h2=rows[0],rows[1],rows[2]
data=[r for r in rows[3:] if r[0] and str(r[0])[:2].isdigit()]
out={}
for c in range(1,len(h0)):
    if h1[c]!='KFZ' or not h0[c]: continue
    sid=h0[c].split(' - ')[0].strip()
    if sid not in IDS: continue
    wd=[[] for _ in range(24)]; we=[[] for _ in range(24)]
    for r in data:
        v=r[c]
        if not isinstance(v,(int,float)): continue
        d=datetime.datetime.strptime(r[0],'%d.%m.%Y %H:%M')
        (wd if d.weekday()<5 else we)[d.hour].append(v)
    m=lambda L:[round(sum(x)/len(x),1) if x else 0 for x in L]
    o=out.setdefault(sid,{'name':h0[c].split(' - ',1)[1],'dirs':[]})
    o['dirs'].append({'dir':h2[c].split(' - ',1)[1],'werktag':m(wd),'wochenende':m(we)})
json.dump(out,open(P.daten('profiles.json'),'w',encoding='utf8'),ensure_ascii=False,indent=0)
for k,v in out.items(): print(k,v['name'],[ (d['dir'],round(sum(d['werktag']))) for d in v['dirs']])
