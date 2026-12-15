# Plan: Von der Innsbruck-Karte zur allgemeinen Stadtsimulation

Stand: 15.12.2026 · Ausgangspunkt: Commit `2ac7ae9`

## 1. Ziel

Aus den Werkzeugen für Innsbruck wird ein Baukasten, der **jede Stadt** abbilden kann:

1. **Beliebige Städte:** Eine Stadt wird über eine Konfigurationsdatei beschrieben, nicht über Code. Wo es amtliche Daten gibt, werden sie verwendet, sonst nationale oder globale.
2. **Simulieren statt schätzen:** Der Verkehr entsteht aus einzelnen Menschen mit Tagesabläufen (agentenbasiert) und nicht mehr aus einem Gravitationsmodell, das an Zählwerte angepasst wird.
3. **Echte Daten, wo es sie gibt:** Für Bus und Bahn gelten die echten Fahrpläne (GTFS), wo möglich auch echte Verspätungen (GTFS-Realtime). Zählstellen dienen zur Prüfung und nicht mehr als Grundlage.
4. **Jede Zahl hat eine Herkunft:** Für jeden Wert ist sichtbar, ob er gemessen, amtlich, aus Fahrplänen abgeleitet, simuliert oder geschätzt ist.

## 2. Was heute Innsbruck-spezifisch ist

| Stelle | Problem |
|---|---|
| `verkehrsmodell.py`, `heat.py`, `tiris_laden.py` | Bounding Box `47.17/11.235/47.34/11.545` steht fest im Code |
| `KX = …cos(47.26)` u. a. | Gradnetz-Rechnung mit fester Breite statt metrischem Bezugssystem |
| `tiris_laden.py`, `bloecke.py` (`KL`) | Realnutzung und Gebäudehöhen nur für Tirol, Klassennamen fest verdrahtet |
| `widmung.py` | Widmungsschlüssel nur für Tirol |
| `traffic.py` (`ST = [...]`) | Zählstellen von Hand eingetragen |
| `doerfer.py` (`DORF`, `GEW`) | Ortsnamen fest im Code |
| `content.json` | handgeschriebene Texte |
| Schwellen (EFH ≤ 260 m², 3,1 m/Geschoß, 6 Geschäfte/ha …) | für Innsbruck abgestimmt, für andere Städte ungeprüft |
| `index.html` | alle Daten eingebettet. Das reicht nicht für größere Städte und nicht für Millionen von Agentenbewegungen |

Was gut übertragbar ist: Raster-Generalisierung, Blockbildung, Namensgebung, Kalibrierung und Prüfung gegen OSM. Diese Methoden bleiben, sie bekommen nur andere Eingaben.

## 3. Zielarchitektur

```
staedte/<stadt>.toml          Stadtprofil: Gebiet, Land, Datenquellen, Parameter
        │
        ▼
[1] Datenbeschaffung          Adapter je Quelle, mit Cache, einheitliches Schema (GeoParquet, metrisch/UTM)
        │
        ▼
[2] Stadtmodell               Baublöcke, Gebäude (Nutzung, Geschoßfläche), Netze (Straße, Rad, Fuß, ÖV)
        │
        ├──► [3] Analyse      Inseln der fragmentierten Stadt, Heatmaps, Widmung   (heutige Werkzeuge, verallgemeinert)
        │
        ▼
[4] Synthetische Bevölkerung  Personen, Haushalte, Wohnort, Arbeits-/Ausbildungsort
        │
        ▼
[5] Tagespläne + Moduswahl    Aktivitätenketten, Verkehrsmittel
        │
        ▼
[6] Simulation                Fahrten auf Straßen- und ÖV-Netz, Stau, Fahrplan
        │
        ▼
[7] Kalibrierung/Prüfung      Zählstellen, Pendlermatrix, Modal Split, Fahrzeiten
        │
        ▼
[8] Ausgabe                   Kacheln (PMTiles) + Web-Oberfläche mit Stadtwahl und Szenarien
```

### 3.1 Stadtprofil (Beispiel)

```toml
name = "Innsbruck"
gebiet = { osm_relationen = [8182617], nachbargemeinden = true, puffer_m = 300 }
land = "AT"; region = "AT-7"                 # wählt die Adapter
zeitzone = "Europe/Vienna"

[quellen]
landnutzung = ["tiris_realnutzung", "urban_atlas", "osm"]   # Reihenfolge = Vorrang
gebaeude    = ["tiris_gebaeude", "osm", "overture"]
widmung     = ["tiris_widmung"]
bevoelkerung= ["statat_raster_100m", "ghsl"]
oev         = ["gtfs:vvt", "gtfs:oebb"]
zaehlstellen= ["tirol_vz", "asfinag"]

[parameter]                                  # Vorgaben, je Stadt überschreibbar
efh_max_m2 = 260
geschosshoehe_m = 3.1
```

### 3.2 Datenadapter mit Qualitätsstufen

Jeder Adapter liefert dasselbe Schema. Fehlt eine amtliche Quelle, springt der nächste ein, und die Herkunft wird mitgespeichert.

| Bedarf | A: lokal/amtlich | B: national | C: global (Rückfall) |
|---|---|---|---|
| Grenzen | Landes-GIS | Statistik Austria, BKG | OSM |
| Landnutzung | tiris-Realnutzung | ATKIS (DE), CORINE | Copernicus Urban Atlas (EU-Städte), OSM-Landuse |
| Gebäude + Höhe | tiris-Gebäude (Laserscan) | LoD2-Daten der Länder (DE, oft offen) | Overture Maps, OSM, Microsoft/Google Footprints |
| Widmung | Gemeinde/Land | z. T. Bebauungspläne (XPlanung) | keine: Ableitung aus Landnutzung |
| Bevölkerung | Melderegister-Raster | Statistik Austria 100-m-Raster, Zensus 2022 100 m (DE) | GHSL, WorldPop |
| Beschäftigte | Arbeitsstättenzählung | Abgestimmte Erwerbsstatistik | Schätzung aus POIs/Gebäuden |
| Pendelströme | — | Pendlermatrix Statistik Austria, BA-Pendlerdaten (DE) | LODES (USA), sonst Gravitationsmodell |
| Fahrpläne | Verbund-GTFS (VVT, IVB) | nationale Feeds (DELFI in DE) | Mobility Database, Transitland |
| Echtzeit | GTFS-RT des Verbunds | — | — |
| Verkehrszählung | Landeszählstellen | ASFINAG, BASt | sonst keine: dann nur Plausibilitätsprüfung |
| Mobilitätsverhalten | städtische Erhebung | „Österreich unterwegs“, MiD (DE) | Literaturwerte |

### 3.3 Simulation: Bausteine und Werkzeugwahl

**a) Echte Reisezeiten (früher und hoher Nutzen):**
- **Einsatz:** R5 über `r5py`, für Fuß, Rad, Auto und ÖV mit den echten GTFS-Fahrplänen, abhängig von Wochentag und Uhrzeit.
- **Ergebnis:** Reisezeitmatrizen und Isochronen.
- **Bezug zum Thema:** Das passt direkt zur fragmentierten Stadt: Wie gut sind die Inseln voneinander und von den Wohngebieten aus erreichbar, mit welchem Verkehrsmittel, zu welcher Uhrzeit?
- **Echtzeit:** GTFS-RT wird über Wochen mitgeschrieben. So werden aus Soll-Fahrzeiten tatsächliche Fahrzeiten mit Streuung, etwa die Verspätung der Linie R zur Hauptverkehrszeit.

**b) Synthetische Bevölkerung:**
- Rasterbevölkerung wird auf Wohngebäude verteilt, gewichtet nach Wohnfläche.
- Alter, Haushaltsgröße und Erwerbsstatus werden per IPF an die Gemeindestatistik angepasst.
- Arbeits- und Ausbildungsorte werden doppelt beschränkt zugeordnet: Die Pendlermatrix gibt die Ströme zwischen Gemeinden vor, innerhalb der Gemeinde wird nach Beschäftigten je Gebäude verteilt.

**c) Tagespläne:**
- Aktivitätenketten (Wohnen → Arbeit → Einkauf → Wohnen) werden aus der Mobilitätserhebung gezogen, passend nach Person.
- Die Ziele für Einkauf und Freizeit kommen aus den Inseln und POIs.

**d) Verkehrsfluss.** Empfehlung: **MATSim**, mit der Pipeline-Struktur von *eqasim*.
- **Warum MATSim:** Es ist der Standard für agentenbasierte Stadtmodelle. Es verbindet Auto, ÖV mit Fahrplan (GTFS über `pt2matsim`) und Stau, und Agenten passen ihre Pläne an (Ko-Evolution).
- **Größe:** Für Innsbruck plus Umland (etwa 300 000 Personen) reicht eine 10-%-Stichprobe auf einem Laptop.
- **Alternativen:**
  - *SUMO*: mikroskopisch, gut für einzelne Kreuzungen, für ganze Städte zu schwer.
  - *eigene mesoskopische Warteschlangen-Simulation* in Python/Rust: volle Kontrolle, aber viel Arbeit und kaum geprüft.
- **Rückfall:** Das heutige Gravitationsmodell bleibt als „Schnellmodus“, für Städte ohne Mobilitätsdaten und als Vergleich.

**e) Kalibrierung und Prüfung (ehrlich getrennt):**
- **Kalibrierung an:** Modal Split der Erhebung und Pendlermatrix.
- **Prüfung an Daten, die nicht zur Kalibrierung dienen:** Zählstellen (heute wird das Modell an 39 Zählwerte angepasst, künftig dienen sie zur Prüfung) und gemessene ÖV-Fahrzeiten aus GTFS-RT.
- **Bericht je Stadt:** eine Gütetabelle wie heute im README, etwa „R² Zählstellen“ und „Fehler Modal Split“.

**f) Szenarien.** Das ist der eigentliche Mehrwert einer Simulation. Man ändert etwas und vergleicht:
- eine neue Tramlinie (GTFS-Variante)
- eine gesperrte Brücke
- ein neues Einkaufszentrum
- eine neue Wohnanlage mit 2 000 Personen

### 3.4 Oberfläche

- **Kartenbibliothek:** von Leaflet mit eingebettetem JSON zu **MapLibre GL + deck.gl**.
  - Vektorkacheln als **PMTiles**: eine Datei je Stadt, statisch hostbar, also weiter GitHub Pages oder ein Objektspeicher.
  - Agenten als `TripsLayer`: Jedes Partikel ist eine simulierte Person mit echtem Weg.
- **Stadtwahl:** über ein Startmenü, Szenarienvergleich über einen Schieberegler.
- **Herkunft sichtbar:** Ein Symbol zeigt je Ebene, wie die Werte entstanden sind (gemessen, amtlich, simuliert oder geschätzt).
- **Große Daten:** Simulationsausgaben kommen nicht ins Git. Sie liegen als Release-Assets oder in einem Bucket, im Repo nur Manifest und Prüfsummen.

### 3.5 Technik

- **Paketstruktur:** Python-Paket `stadtsim/` mit einer Kommandozeile: `stadtsim bauen innsbruck`, `stadtsim simulieren innsbruck --szenario tram-o`.
- **Abläufe:** mit **Snakemake**. Jeder Schritt wird gecacht und nur bei geänderten Eingaben neu berechnet.
- **Bibliotheken:** GeoPandas/Shapely 2, `pyogrio`, DuckDB Spatial (für Overture), `r5py`, Java 21 für MATSim und R5.
- **Container:** ein Docker-Image, damit Java und Python zuverlässig zusammenspielen.
- **Tests:**
  - **Regression:** Innsbruck dient als Referenz, die Prüfwerte aus dem README werden zu Tests.
  - **CI:** eine kleine Teststadt (etwa Hall in Tirol) läuft vollständig durch.

## 4. Phasen

| Phase | Inhalt | Fertig, wenn … | Aufwand (grob) |
|---|---|---|---|
| **0 Umbau** | Paketstruktur, Stadtprofil, metrisches Bezugssystem, keine festen Koordinaten und Namen mehr, Snakemake | Innsbruck baut aus `innsbruck.toml` und liefert dieselben Prüfwerte wie heute | 2–3 Wochen |
| **1 Datenadapter** | Adapter A/B/C mit Herkunftsangabe, globale Rückfälle (OSM, Overture, Urban Atlas, GHSL) | **Salzburg** (anderes Bundesland, keine tiris-Daten) und **Freiburg** (DE) bauen ohne Codeänderung, mit Gütetabelle | 3–4 Wochen |
| **2 Echte Reisezeiten** | GTFS laden, R5/`r5py`, Erreichbarkeit der Inseln, Isochronen, Mitschnitt von GTFS-RT | Karte „Erreichbarkeit nach Uhrzeit und Verkehrsmittel“; Stichprobe gegen Fahrplanauskunft ±2 min | 2–3 Wochen |
| **3 Neue Oberfläche** | MapLibre/deck.gl, PMTiles, Stadtwahl, Herkunftssymbole | Alle heutigen Ansichten für 3 Städte, Ladezeit < 3 s | 3 Wochen |
| **4 Synthetische Bevölkerung** | Personen und Haushalte, Wohn- und Arbeitsorte | Abweichung zur Gemeindestatistik < 2 %, Pendlermatrix getroffen | 3 Wochen |
| **5 Agentensimulation** | Tagespläne, Moduswahl, MATSim mit ÖV, Animation einzelner Agenten | Innsbruck: R² an Zählstellen ≥ heutigem Wert, *ohne* Anpassung an die Zählstellen | 6–8 Wochen |
| **6 Szenarien** | Netz-/Fahrplan-/Nutzungsänderungen, Vergleichsansicht | 3 Beispielszenarien mit Vorher/Nachher | 2–3 Wochen |
| **7 Weitere Städte** | eine Stadt außerhalb des deutschen Sprachraums (z. B. Ljubljana oder eine US-Stadt mit LODES) | läuft nur mit globalen Daten, mit ehrlicher Gütetabelle | laufend |

Phase 2 bringt schon nach Phase 0 echte Daten in die Karte und kann vor Phase 1 vorgezogen werden.

## 5. Risiken und offene Punkte

- **Lizenzen:** Der VVT-GTFS kommt über data.mobilitaetsverbuende.at (Registrierung nötig). Die Weitergabe abgeleiteter Daten muss geprüft werden. Bei Statistik Austria (100-m-Raster) und der Mobilitätserhebung „Österreich unterwegs“ (Zugang auf Antrag) gilt dasselbe.
- **Schwellenwerte:** Die Regeln der Inseln sind für Innsbruck gewählt. Für andere Städte braucht es Vorgaben je Stadttyp, geprüft gegen OSM wie heute.
- **Borsdorfs Modell:** Es beschreibt europäische und lateinamerikanische Städte. Für US-Städte braucht es eventuell andere Kategorien oder zumindest eine andere Lesart.
- **Rechenaufwand:** MATSim mit ÖV für eine Großstadt dauert Stunden. Deshalb Stichproben (1–10 %) und vorberechnete Ergebnisse statt Rechnen im Browser.
- **Echtzeitdaten ÖV (Stand 15.12.2026):** Für Tirol gibt es keinen offenen GTFS-RT-Feed. data.mobilitaetsverbuende.at bietet nur Soll-Fahrpläne an. Die Apps (IVB Scout, SmartRide) nutzen interne EFA- bzw. HAFAS-Schnittstellen mit App-Schlüsseln. Diese sind nicht offiziell freigegeben, können jederzeit wechseln und sind für ein Forschungswerkzeug mit veröffentlichten Daten ungeeignet. Weg: Forschungszugang anfragen, bei MVO (services@mobilitaetsverbuende.at), IVB oder VAO (support@verkehrsauskunft.at, ReST-API mit Angeboten für Studierende). Bis dahin rechnet Phase 2 mit Soll-Fahrzeiten.
- **Kommerzielle Verkehrsdaten:** TomTom, HERE und Google Routes wären „echt“, sind aber kostenpflichtig, und gespeicherte Werte dürfen meist nicht weitergegeben werden. Vorschlag: nur zur internen Prüfung, nicht in der öffentlichen Karte.

## 6. Entscheidungen

1. **Anspruch: Forschungswerkzeug** (entschieden am 15.12.2026). Damit gelten alle Phasen, und Abschnitt 7 kommt hinzu.
2. **Java (MATSim):** Vorschlag ja, weil MATSim für Forschung der übliche, nachvollziehbare Standard ist. Eine eigene Simulation müsste erst ihre Gültigkeit belegen.
3. **Hosting:** weiter statisch (GitHub Pages + PMTiles) für die Ergebnisse. Szenarien laufen lokal oder auf einem Rechenserver und werden als fertige Ergebnisse veröffentlicht.

## 7. Zusätzliche Anforderungen an ein Forschungswerkzeug

**Reproduzierbarkeit:**
- **Datenstand:** Jeder Lauf hält fest, welche Daten er verwendet hat. Ein Manifest nennt Quelle, Abrufdatum und Prüfsumme jeder Rohdatei, und die Rohdaten werden archiviert.
- **Zufall:** Feste Zufallszahlen (Seeds) für Bevölkerung, Tagespläne und Simulation.
- **Umgebung:** Ein Docker-Image mit festen Versionen. Jede Ausgabe nennt Commit, Image und Stadtprofil.
- **Erneut rechnen:** Ein Befehl rechnet eine veröffentlichte Abbildung vollständig neu.

**Unsicherheit statt Punktwerten:**
- **Mehrere Läufe:** Jedes Szenario läuft mehrfach (Seeds, Stichproben), und die Karte zeigt Spannweiten.
- **Sensitivität:** Wie stark ändern sich Ergebnisse, wenn man Schwellen der Inseln, Parameter der Moduswahl oder die Stichprobengröße ändert? Gerechnet wird mit Sobol- oder Morris-Verfahren auf dem Schnellmodell, Stichproben davon mit MATSim.
- **Herkunftssymbole:** Die Kennzeichnung je Wert (Abschnitt 3.4) zeigt zusätzlich, wie unsicher er ist.

**Validierung als eigener Baustein:**
- **Prüfdaten:** Je Stadt gibt es einen festen Satz zurückgehaltener Prüfdaten, die nie zur Kalibrierung dienen.
- **Bericht:** Ein Validierungsbericht wird automatisch erzeugt (HTML/PDF) und für jede Stadt veröffentlicht.
- **Vergleiche:**
  - Schnellmodell gegen MATSim
  - Inseln gegen Copernicus Urban Atlas
  - Reisezeiten gegen Fahrplanauskunft und GTFS-RT

**Datenzugang jetzt beantragen (lange Vorlaufzeit):**
- „Österreich unterwegs 2013/14“ (Mobilitätserhebung, Zugang auf Antrag beim BMK)
- Pendlermatrix und 100-m-Raster in voller Auflösung bei Statistik Austria (Prüfen: was davon ist frei?)
- Registrierung bei data.mobilitaetsverbuende.at (GTFS VVT, ÖBB), Anfrage zu GTFS-RT der IVB
- für Freiburg: MiD-Daten (Zugang über die Clearingstelle Verkehr des DLR)

**Veröffentlichung:**
- **Code:** unter freier Lizenz (z. B. MIT oder EUPL), Datenprodukte unter CC BY 4.0, soweit die Quellen das erlauben.
- **Methodenbeschreibung:** wächst mit jeder Phase und ist später Grundlage für ein Paper oder eine VWA/Diplomarbeit.
- **Zitierbarkeit:** Versionen bekommen eine DOI über Zenodo.

**Zusätzlicher Aufwand:** etwa +30 % gegenüber der Phasentabelle, vor allem in den Phasen 4–6.
