"""Barrieren (Autobahnen, Fluss, Bahn) aus dem OSM-Auszug (roh/barrieren.json, osm_linien.py).  Aufruf: python -m stadtsim.schritte.lines <stadt>

Ausgabe: daten/lines.geojson
Hinweis: Die eingecheckte lines.geojson für Innsbruck stammt aus einer früheren, teils händischen Fassung dieses
Schritts (Ausschnitt von Hand). Neu berechnet reicht sie über alle Gemeinden des Untersuchungsgebiets, ohne Tunnel.
"""
import json,sys,math,collections
from stadtsim.profil import aus_argv
P=aus_argv()
AB=tuple(P['verkehr']['autobahnen'])
d=P.json('roh','barrieren.json')
def dp(pts,eps):
    if len(pts)<3: return pts
    a,b=pts[0],pts[-1]; dm=0; idx=0
    for i in range(1,len(pts)-1):
        p=pts[i]; dx,dy=b[0]-a[0],b[1]-a[1]; L=dx*dx+dy*dy
        t=0 if L==0 else max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/L))
        dist=math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)
        if dist>dm: dm,idx=dist,i
    return dp(pts[:idx+1],eps)[:-1]+dp(pts[idx:],eps) if dm>eps else [a,b]
def merge(ways):
    ways=[w[:] for w in ways]; out=[]
    while ways:
        r=ways.pop(0); ch=True
        while ch:
            ch=False
            for i,w in enumerate(ways):
                if w[0]==r[-1]: r+=w[1:]
                elif w[-1]==r[0]: r=w[:-1]+r
                elif w[-1]==r[-1]: r+=w[::-1][1:]
                elif w[0]==r[0]: r=w[::-1][:-1]+r
                else: continue
                ways.pop(i); ch=True; break
        out.append(r)
    return out
groups=collections.defaultdict(list); pois=[]
for e in d['elements']:
    t=e.get('tags',{})
    if e['type']=='way' and 'geometry' in e and (t.get('highway')=='motorway' or t.get('waterway')=='river' or t.get('railway')=='rail'):
        g=[(round(p['lon'],5),round(p['lat'],5)) for p in e['geometry']]
        if t.get('highway')=='motorway':
            ref=t.get('ref','?').split(';')[0]
            if ref in AB: groups[ref].append(g)
        elif t.get('waterway'): groups['inn'].append(g)
        else: groups['rail:'+t.get('name','')].append(g)
    else:
        c=e.get('center') or {'lat':e.get('lat'),'lon':e.get('lon')}
        pois.append((t.get('name'),{k:v for k,v in t.items() if k in('shop','amenity','office','aerial','aerialway','railway','aeroway','building','addr:street')},c))
print({k:len(v) for k,v in groups.items()})
EPS=6.0      # Vereinfachung in Metern: die Linien sind nur Kartenzeichen und Trennlinien der Inseln
from shapely.geometry import shape, LineString, MultiLineString
from shapely.ops import unary_union, linemerge
# nur innerhalb der Gemeinden des Untersuchungsgebiets (dort entstehen die Inseln)
GEB=P.proj.zu_m(unary_union([shape(f['geometry']).buffer(0) for f in P.json('daten','boundaries.geojson')['features'] if f['properties']['kind']=='gemeinde'])).buffer(150)   # Puffer schließt Spalten zwischen den (vereinfachten) Gemeindegrenzen; der Inn ist oft selbst die Grenze
feats=[]
for gid,kind in [(r,'motorway') for r in AB]+[('bahn','rail'),('inn','river')]:
    ws=[w for k,v in groups.items() if k==gid or (gid=='bahn' and k.startswith('rail:')) for w in v]
    if not ws: continue
    m=linemerge(unary_union([P.proj.zu_m(LineString(w)) for w in ws if len(w)>1])).intersection(GEB)
    ls=[g for g in getattr(m,'geoms',[m]) if g.geom_type=='LineString' and g.length>=50]
    if not ls: continue
    g=P.proj.zu_ll(MultiLineString([x.simplify(EPS) for x in ls]))
    co=[[[round(x,5),round(y,5)] for x,y in l.coords] for l in g.geoms]
    feats.append({'type':'Feature','properties':{'id':gid.lower(),'kind':kind},'geometry':{'type':'MultiLineString','coordinates':co}})
json.dump({'type':'FeatureCollection','features':feats},open(P.daten('lines.geojson'),'w',encoding='utf8'),separators=(',',':'))
print(len(feats),'Linien')
