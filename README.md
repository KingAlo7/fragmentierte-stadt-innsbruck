# Die fragmentierte Stadt – Innsbruck

Interaktive Karte zum Stadtmodell der **fragmentierten Stadt** nach Axel Borsdorf für Innsbruck und alle Nachbargemeinden (plus Götzens). Gebaut für eine Präsentation in der Oberstufe.

**Live:** https://kingalo7.github.io/fragmentierte-stadt-innsbruck/

Die Karte ist eine einzige Datei, [`index.html`](index.html), in der alle Daten eingebettet sind. Die Werkzeuge werden gerade zu einer allgemeinen Stadtsimulation ausgebaut (siehe [`PLAN-Stadtsimulation.md`](PLAN-Stadtsimulation.md)). Leaflet und die Grundkarten werden aus dem Netz geladen.

## Ansichten

| Tab | Inhalt |
|---|---|
| **Karte** | Inseln der fragmentierten Stadt: Konsum, Gewerbe & Produktion, Wohnen, Bildung & Wissen, Erholung & Freizeit, dazu Barrieren (Autobahn, Bahn, Inn, Flughafen) |
| **Wohnen im Detail** | Heatmap der drei Bauformen des Wohnens: Einfamilienhäuser, Mehrfamilienhäuser und Großwohnanlagen. Mischfarben zeigen gemischte Bebauung |
| **Heatmap** | Dichteoberflächen aller Kategorien: entweder gemischt oder je eine Kategorie einzeln |
| **Erreichbarkeit** | Minuten von jeder Wohnlage zur nächsten Insel einer Kategorie, zu Fuß, mit Rad, Auto und Öffis nach echtem Fahrplan und Uhrzeit |

Zusätzliche Ebenen:
- **Verkehr:** Belastung jeder Straße über den Tag (Werktag und Wochenende), als Animation
- **Flächenwidmung:** amtliche Widmung
- **Stadtteilgrenzen**

## Methoden (kurz)

### 1. Heatmap (`heat.py`)
- **Raster:** 75 m. Je Zelle werden Indikatoren aufsummiert:
  - Gebäude aus OSM, gewichtet nach Grundfläche oder Geschoßfläche
  - Geschäfte, Lokale, Betriebe, Schulen, Sport- und Spielplätze (POIs)
  - Landnutzungsflächen aus OSM
  - **amtliche Flächenwidmung**, zum Beispiel Gewerbegebiet, Kerngebiet oder Sonderfläche Sport/Grünanlage
- **Wohngebäude:** Gebäude ohne genaue Angabe (`building=yes`) gelten als Wohngebäude, wenn sie in einer Wohn- oder Mischwidmung liegen. Die Bauform hängt dann von Grundfläche und Geschoßzahl ab:
  - Einfamilienhaus: höchstens 260 m² und höchstens 3 Geschoße
  - Großwohnanlage: ab 7 Geschoßen oder ab 1100 m² Grundfläche
  - Mehrfamilienhaus: alles dazwischen
- **Glättung und Normierung:** Gauß-Kerndichte mit σ ≈ 195 m. Jede Kategorie wird auf ihr 99,5-%-Perzentil normiert (= 100 %).
- **Darstellung „Alle Kategorien“:**
  - Der Farbton ist das Mittel der Kategorienfarben, gewichtet mit v³.
  - Die Deckkraft folgt der stärksten Kategorie.
  - So bleiben Übergänge und Mischgebiete sichtbar.

### 2. Inseln / Flächen (`tiris.py`, `bloecke.py`, `inseln.py`)
- **Grundlage:** amtliche Realnutzungskartierung des Landes Tirol (tiris „Landnutzung“, M 1:1000, Stand 1.10.2025). Straßen und Bahn sind dort eigene Flächen, jede Siedlungsfläche ist also ein Baublock zwischen Straßen.
- **Kategorie je Block:**

  | Realnutzung | Kategorie |
  |---|---|
  | Wohnnutzung, Mischnutzung, Anwesen | Wohnen. Gemischte Blöcke mit Kern- oder Handelswidmung und mindestens 6 Geschäften je ha werden Konsum |
  | Industrie und Gewerbe | Gewerbe. Überwiegend als Handel gewidmet: Konsum |
  | Sonstige Nutzung: Handel | Konsum |
  | Grünanlagen, Sport, Golf, Camping, Freizeit | Erholung & Freizeit. Schipisten am Berg sind ausgenommen |
  | Flugverkehr und OSM-Flughafengelände | Barriere |
  | überwiegend als Bildung gewidmet oder OSM-Schul- bzw. Hochschulgelände | Bildung |
  | Sonstige Nutzung, etwa Kliniken | nach Widmung, sonst wie die Nachbarblöcke |

- **Bauform:** Sie stammt aus den amtlichen Gebäuden (tiris „Gebäude“, Höhe aus Laserscan). Die Geschoßzahl ist die Höhe geteilt durch 3,1 m:
  - Einfamilienhaus: höchstens 260 m² und höchstens 3 Geschoße
  - Großwohnbau: ab 7 Geschoßen, oder ab 1100 m² Grundfläche mit mindestens 4 Geschoßen
  - Mehrfamilienhaus: alles dazwischen
  - Je Insel werden die Anteile nach Geschoßfläche angegeben.
- **Generalisierung (10-m-Raster):**
  - Siedlungsgebiet = alle Blöcke plus Straßen und Lücken dazwischen (Schließen mit 30 m; Löcher unter 3 ha werden gefüllt).
  - Straßenflächen, Lücken und Blöcke ohne Kategorie bekommen die Nutzung des nächstgelegenen Blocks. Blöcke mit „sonstiger Nutzung“ werden vorher, wo möglich, nach ihrer Widmung zugeordnet.
  - Ein Mehrheitsfilter (70 m) glättet den Flickenteppich. Flecken unter 2 ha (Bauformen: 1 ha) gehen an die umgebende Nutzung.
  - Nur Hauptstraßen (OSM secondary und höher), Autobahn, Bahn und Inn teilen die Gebiete, als feine Linie. Die Straßenfläche selbst ist gefüllt.
  - Die Gebiete werden an Gemeindegrenzen geteilt.
  - Dadurch verschwinden kleine Schulen und Läden in ihrer Umgebung. Bildung und Konsum zeigen nur noch größere Standorte.
- **Namen:** Bezeichnung + Ort (+ Bauform), etwa „Wohngebiet Dreiheiligen, Pradl, Reichenau – Mehrfamilienhäuser“.
  - **Bezeichnung:** Eigenname aus OSM, wenn ein benanntes Gelände mindestens die halbe Insel ausmacht. Bei Gewerbe zählen Gebietsnamen wie „Gewerbegebiet Roßau“. Sonst steht die genaue Nutzung da.
  - **Ort:** alle OSM-Ortsteile in der Insel, sonst der nächste bis 300 m, sonst Stadtteil oder Gemeinde.
- **Prüfung** (Stand vor der Generalisierung): Die straßengenauen Blöcke wurden gegen OSM-Objekte geprüft, die nicht zur Abgrenzung verwendet wurden. Der Anteil, der in der Insel der passenden Kategorie liegt, ist deutlich gestiegen:

  | OSM-Objekte | vorher (Heatmap-Blobs) | jetzt |
  |---|---|---|
  | Parks und Sportplätze | 39 % | 69 % |
  | Industrieflächen | 30 % | 53 % |
  | Einkaufszentren | 55 % | 69 % |
  | Schulen und Hochschulen | 46 % | 71 % |

  Gewerbeinseln sind zu 89 % als Gewerbegebiet gewidmet.
- **Texte:** Handgeschriebene Texte aus `inhalte.json` werden ergänzt, wenn eine Insel derselben Kategorie überlappt.

### 3. Verkehr (`tagesgang.py`, `zaehlstellen.py`, `verkehr.py`)
- **Messdaten:**
  - Zählstellen des Landes Tirol: Stundenwerte vom September 2026, Jahreswerte 2024/25
  - ASFINAG-Zählstellen an A12/A13
  - Daraus entstehen mittlere Tagesganglinien je Richtung für Werktag und Wochenende.
- **Modell für alle übrigen Straßen:**
  - **Straßennetz:** aus OSM (Wohnstraßen und größer)
  - **Gravitationsmodell:**
    - Wohnorte: Wohnfläche auf einem 300-m-Raster
    - Ziele: Arbeits- und Versorgungsflächen
    - Beide werden je Gemeinde auf Einwohner und Beschäftigte von Statistik Austria skaliert.
  - Dazu kommen Einfallstraßen und Autobahn-Anschlüsse als Quellen und Ziele.
  - **Umlegung:** auf kürzeste Wege (Dijkstra) mit Kapazitätsbeschränkung (BPR, 2 Iterationen)
- **Kalibrierung:**
  - Robuste nicht-negative Kleinste-Quadrate-Anpassung (NNLS) an 39 Zählwerte, Rohmodell R² ≈ 0,78
  - Danach eine lokale Korrektur entlang derselben Straße
  - Die Tagesganglinien je Verkehrskomponente (Hinweg, Rückweg, Sonstiges, Durchgang) werden an die gemessenen Stundenwerte angepasst und über 3 Stunden geglättet.
- **Animation:** Die Dichte der Partikel ist proportional zur Verkehrsmenge.

### 4. Flächenwidmung (`widmung.py`)
- Die tiris-Widmung wird in vereinfachte Klassen eingeteilt: Gewerbe, Handel, Kern, Misch, Wohnen, gefördertes Wohnen, Dorf, Bildung, Betrieb, Freizeit, Beherbergung und Sonstiges.
- Freizeit umfasst Grünanlagen, Sport- und Spielplätze, Kleingärten und Golfplätze.
- Sie fließt in Heatmap und Inseln ein und ist auch als eigene Ebene sichtbar. Dazu kommen die EKZ-Zonen der Raumordnung.

### 5. Erreichbarkeit (`erreichbarkeit.py`)
- **Router:** [R5](https://github.com/conveyal/r5) über `r5py`, auf dem OSM-Wegenetz und den echten Fahrplänen (GTFS)
- **Wohnlagen:** Mittelpunkte eines 250-m-Rasters in den Wohninseln (410 Punkte)
- **Ziele:** Punkte im Abstand von 150 m in jeder Insel von Konsum, Gewerbe, Bildung und Erholung, dazu ein Punkt je Insel. Eine Insel gilt als erreicht, sobald einer ihrer Punkte erreicht ist.
- **Öffis:** VVT-Fahrplan (Bus, Tram, Stubaitalbahn) und Eisenbahn-Fahrplan (S-Bahn, Fernverkehr), Stand Dezember 2026. Median der Reisezeit über alle Abfahrten in 30 Minuten ab der gewählten Uhrzeit, mit Fußwegen und Wartezeit. Stichtage: Dienstag 19.1.2027 und Sonntag 24.1.2027 (außerhalb der Ferien).
- **Stichprobe (`oev_stichprobe.py`):** 20 zufällige Haltestellenpaare mit direkter Verbindung. Die Ankunftszeit liest ein eigenes Skript aus `stop_times.txt`, R5 rechnet dieselbe Fahrt. Ergebnis: 20 von 20 innerhalb von ±2 min, die meisten auf die Minute. Die Tabelle steht in `daten/oev_stichprobe.json` und lässt sich in der Fahrplanauskunft nachschlagen.
- **Auto:** freie Fahrt nach Straßenklasse und Tempolimit, ohne Stau und Parkplatzsuche. Damit sind die Autozeiten eine Untergrenze.
- **Grenze:** Was nicht in 90 Minuten erreichbar ist, wird grau dargestellt.

## Datenquellen

| Daten | Quelle | Lizenz |
|---|---|---|
| Gebäude, POIs, Landnutzung, Straßen, Grenzen | © OpenStreetMap-Mitwirkende (BBBike-Auszug Innsbruck, 12.12.2026) | ODbL |
| Realnutzung (Landnutzung), Gebäude mit Höhen, Flächenwidmung, Einkaufszentren | Land Tirol – tiris | CC BY 4.0 |
| Verkehrszählung | Land Tirol, ASFINAG | öffentliche Zähldaten |
| Einwohner, Beschäftigte je Gemeinde | Statistik Austria, Abgestimmte Erwerbsstatistik 2024 | CC BY 4.0 |
| Bevölkerung im 100-m-Raster, Alter × Geschlecht je Gemeinde (1.1.2026), Haushaltsprognose, Gebäude- und Wohnungszählung (Bezirke) | Statistik Austria (INSPIRE, OGD) | CC BY 4.0 |
| Zensus 2022: 100-m-Gitter (Einwohner, Alter, Haushalte, Gebäude, Wohnungen, Wohnfläche, Miete) und Regionaltabellen | Statistisches Bundesamt (Destatis) | dl-de/by-2-0 |
| Fahrpläne (GTFS): VVT (Datensatz 57) und Eisenbahn (Datensatz 66), Stand 12./15.12.2026 | Datenquelle: Mobilitätsverbünde Österreich OG – data.mobilitaetsverbuende.at | Datenlizenz Mobilitätsverbünde Österreich (Konto nötig); die Zip-Dateien liegen nicht im Repo, ihre Prüfsummen im Manifest |
| Grundkarten | Esri, OpenStreetMap | Nutzungsbedingungen der Anbieter |

Hinweis: Die Widmung ist nicht rechtsverbindlich, verbindlich ist der Plan der Gemeinde. Die Position einiger Zählstellen ist nur ungefähr bekannt.

## App und Simulationskern (ab Phase A)

Das Projekt wird zu einem agentenbasierten Stadtsimulator ausgebaut (siehe [`PLAN-Stadtsimulation.md`](PLAN-Stadtsimulation.md)). Es hat drei Teile:

| Teil | Ordner | Aufgabe |
|---|---|---|
| Datenpipeline (Python) | `stadtsim/` | Rohdaten → Stadtmodell `staedte/<stadt>/modell/` (Schema 3: `modell.json`, `gebaeude.parquet` mit Wohnungen und Einwohnern, `haushalte.parquet`, `personen.parquet` mit Erwerbsstatus und Arbeitsplatz, `betriebe.parquet`, PMTiles, GeoJSON) |
| Simulationskern und Server (Rust) | `kern/` | lädt das Stadtmodell, rechnet in Zeitschritten mit festem Seed; der Server liefert App und Modelle und rechnet Läufe live (WebSocket) |
| App (TypeScript, MapLibre) | `app/` | Stadtwahl, Ansichten, Ebenen, Inspektor, Herkunft jeder Ebene, Live-Simulation |

```bash
cd app && npm ci && npm run build && cd ..          # App bauen
cd kern && cargo run --release -p stadtsim-server -- --wurzel .. --port 8080
# -> http://127.0.0.1:8080  (Stadt wählen, Ansicht, Ebenen; Simulation unter „Simulation live“)
cd kern && cargo test --release                     # Tests des Kerns
```

Ohne Server läuft die App auch statisch (GitHub Pages), dann ohne Live-Simulation und ohne Haushaltsliste im Gebäude-Inspektor. Jede Ebene trägt ihre Herkunftsstufe: A amtlich, B national, C global, L Literaturmodell, S Spielmechanik.

Die Stadtmodelle sind eingecheckt, damit die App ohne Rohdaten läuft (zusammen etwa 85 MB). Neu erzeugt werden sie nur bei Bedarf: `python -m stadtsim bauen <stadt> --nur export`.

### Synthetische Bevölkerung (Phase B)

Jede Person im Gebiet ist ein Datensatz mit Alter, Geschlecht, Haushalt und Wohngebäude. Die Schritte:

1. `bevoelkerung`: amtliches 100-m-Raster (AT: Statistik Austria, DE: Zensus 2022) und Randverteilungen je Gemeinde (Alter × Geschlecht, Haushalte nach Größe und Typ). Österreich hat keine Haushaltsgrößen je Gemeinde; die Verteilung des Bundeslands wird auf die mittlere Haushaltsgröße der Gemeinde geneigt. Am Zensus geprüft liegt die Fehlzuordnung im Median bei 3,6 %.
2. `gebaeude` und `wohnungen`: Die Einwohner und Wohnungen jeder Rasterzelle werden auf die Gebäude verteilt, nach Wohnfläche. Grundlage sind der OSM-Gebäudetyp, Hausnummern und die Nutzung der Insel. In Deutschland werden zusätzlich die Zensus-Gebäudeklassen (1, 2, 3–6, 7–12, 13+ Wohnungen) je Zelle nachgebildet. Geprüft gegen das österreichische Register: Innsbruck hat 80 192 Wohnungen (Register 79 616).
3. `synthese`: iterative Haushaltsbildung nach Gargiulo et al. (2010). Familien entstehen über den Altersabstand Mutter–Kind, Paare über den Altersabstand der Partner, dann folgen Wohngemeinschaften und Alleinlebende. Anstaltsbewohner (Heime, Studentenheime) werden mit eigenem Altersprofil gezogen. Danach werden die Haushalte auf die Wohnungen gesetzt.

Ergebnis (Abnahme Phase B): Alter × Geschlecht und Haushaltsgrößen treffen die Gemeindezahlen, Abweichung unter 0,2 %. Gegen das amtliche Raster sitzen 1–2 % der Personen in einer anderen 100-m-Zelle. Die nationalen Grunddaten bereiten `python -m stadtsim.national_at <rohordner>` und `python -m stadtsim.national_de <rohordner>` auf: AT liegt im Repo, DE (rund 75 MB) wird bei Bedarf neu erzeugt.

### Betriebe und Arbeitsmarkt (Phase C)

Jeder Betrieb ist ein Agent mit Branche (ÖNACE/WZ A*10), Arbeitsplätzen, Gebäude und Öffnungszeiten. Jede erwerbstätige Person hat einen Arbeitsplatz.

1. `arbeitsmarkt`: je Gemeinde Erwerbsbeteiligung, Arbeitsplätze und Pendler.
   - Österreich: Gemeindetabelle von Statistik Austria (Beschäftigte am Arbeitsort, Arbeitsstätten, Erwerbstätigen-, Arbeitslosen- und Auspendlerquote), Erwerbsquoten aus der Erwerbsprognose, Branchenstruktur aus der VGR.
   - Deutschland: Zensus 2022 zu Erwerbstätigkeit.
2. `osm_betriebe` und `betriebe`:
   - Anker: Jeder Laden, jedes Lokal, jede Praxis, jedes Büro und jede Werkstatt aus OSM wird ein Betrieb. Die Zuordnung zu Branche und typischer Größe steht in `stadtsim/vorgaben/betriebe.toml`.
   - Rest: Die übrigen Arbeitsplätze gehen auf die Nichtwohnfläche, die Summe je Gemeinde ist amtlich. Die Zahl der Betriebe folgt den amtlichen Arbeitsstätten.
3. `arbeit`:
   - Erwerbsstatus je Person, mit Abweichung zur amtlichen Erwerbstätigenzahl unter 0,5 %.
   - Pendlerströme aus einem doppelt beschränkten Gravitationsmodell mit Außenzone. Der Auspendleranteil je Gemeinde trifft die amtlichen Werte auf weniger als 0,5 Prozentpunkte.
   - Jede erwerbstätige Person bekommt einen Betrieb, gewählt nach Entfernung und freien Plätzen.

Für Deutschland sind die Beschäftigten am Arbeitsort nicht offen abrufbar. Sie werden aus den Erwerbstätigen am Wohnort geschätzt, deshalb sind Einpendler in die Kernstadt unterschätzt.

### Wohnungsmarkt (Phase F)

Jede Wohnung ist ein Datensatz mit Fläche, Haushalt, Rechtsverhältnis, Miete und Kaufpreis. Die Vorgaben stehen in `stadtsim/vorgaben/wohnungsmarkt.toml`.

1. `wohnungsmarkt`:
   - Wohnungen je Gebäude aus Phase B; die Haushalte werden nach Größe auf die Wohnungen verteilt, der Rest steht leer.
   - Bauperiode: Deutschland aus dem Zensus-Gitter; Österreich hat kein offenes Baujahr je Gebäude, daher Verteilung je Gemeinde aus dem Mikrozensus, zugeteilt nach dem Abstand zu alten Gebäuden (geschätzt, ausgewiesen).
   - Rechtsverhältnis: Österreich nach Mikrozensus Wohnen 2025 (Gebäudegröße, Bundesland, Gemeindegröße, Haushaltsgröße; Gemeinde- und Genossenschaftshäuser nach Bauperiode), Deutschland nach der Eigentümerquote im Zensus-Gitter.
   - Mieten nach Mikrozensus (Rechtsverhältnis, Bauperiode, Gemeindegröße, Mietvertragsdauer) bzw. Zensus-Nettokaltmiete; Kaufpreise nach den Immobilien-Durchschnittspreisen je Bezirk (Statistik Austria).
   - Lagefaktor hedonisch aus der Literatur: Arbeitsplätze in 30 min, Versorgung zu Fuß, Freiraum, Straßenlärm aus der Verkehrssimulation. Das amtliche Niveau je Bezirk bleibt erhalten.
   - Bodenwert = Verkehrswert minus Gebäudewert je m² Grund, über die Nachbarschaft ausgebreitet.
2. `umzuege` (Rechenkern `stadtsim-wohnen`, mehrere Jahre):
   - Umzugswunsch der Mieter aus der Mietvertragsdauer des Mikrozensus, der Eigentümer aus der Literatur.
   - Wohnungswahl per Logit nach Fläche, Kosten im Verhältnis zum Einkommen, Lage, Arbeitsweg und Abstand zur bisherigen Wohnung.
   - Marktmieten folgen dem Leerstand je Zone.

Prüfung ohne Anpassung:
- Bodenwert gegen die Baugrundpreise je Gemeinde (Statistik Austria):
  - Innsbruck: 13 Gemeinden, Rangkorrelation 0,65, Median-Verhältnis 0,94.
  - Salzburg: 8 Gemeinden, Rangkorrelation 0,93, Median-Verhältnis 0,72.
- Umzüge innerhalb der Gemeinden gegen die Binnenwanderung 2020–2024: Verhältnis 1,07 (Innsbruck) und 1,04 (Salzburg).
- Umzüge zwischen den Gemeinden des Gebiets: zu viele, Faktor 1,5–1,7 (bekannte Schwäche).
- Freiburg, Mieten je 100-m-Zelle gegen den Zensus: Korrelation 0,43.

Die App zeigt das in der Ansicht **Wohnen**. Mit dem lokalen Server listet der Inspektor die einzelnen Wohnungen eines Gebäudes.

### Stichproben (Reality Check, Dezember 2026)

Einzelne Fälle, für die es mehr Daten gibt, als das Modell verwendet. Sie stehen in `staedte/<stadt>/stichproben.toml`, gehen nicht in das Modell ein und erscheinen in der Gütetabelle und in der Ansicht **Wirtschaft**.

**Wirtschaft.** Die Prüfung hat drei Fehler gezeigt, die behoben sind:
1. Kennzahlen je Beschäftigtem wurden mit dem Wachstum des Produktionswerts seit 2021 (Corona-Jahr) gegen anders abgegrenzte Beschäftigte hochgerechnet. Löhne in Hotels und Bildung waren dadurch um 50–100 % zu hoch, alle Hotels schrieben Verlust. Jetzt gilt:
   - Marktwirtschaft: Leistungs- und Strukturstatistik 2024 je Abteilung.
   - Öffentlicher Bereich: Input-Output-Tabelle 2021, je Beschäftigtem mit der VGR fortgeschrieben.
2. Hotels bekamen Arbeitsplätze nach Gebäudefläche (Hilton Garden Inn: 200). Jetzt gilt Zimmer × Beschäftigte je Zimmer (56). Der Beherbergungsumsatz ist Nächtigungen × Umsatz je gewerblicher Nächtigung laut LSE, verteilt nach Zimmern.
3. Die Konsumausgaben je Kopf der VGR enthalten die Ausgaben ausländischer Gäste (Inlandskonzept). Sie zählten doppelt und sind jetzt abgezogen.

Ergebnis gegen öffentliche Zahlen, ohne Anpassung:
- Universität Innsbruck: Personal je Kopf 55 300 € (real 51 600 €). Das Modell zählt aber 1,34-mal so viele Beschäftigte wie die Universität.
- Region Innsbruck (LSE, NUTS 3), Umsatz je Arbeitsplatz Modell/LSE: Bau 0,88, Handel 0,78, Gastronomie und Beherbergung 1,22, Industrie 1,84 (österreichisches Mittel, in der Region kleinere Betriebe).
- Im Inspektor eines Betriebs schlüsselt „Wie ist das geschätzt?“ jede Zahl auf.

**Bevölkerung.**
- Freiburg (Zensus-Gitter, je 100-m-Zelle): Die Haushalte wurden bisher nur nach Größe auf die Gebäude verteilt, Paare mit Kindern trafen den Zensus mit einer Korrelation von 0,36. Jetzt steuern Haushaltsgrößen und -typen der Zelle die Verteilung: Paare mit Kindern 0,54, Anteil unter 18 Jahren (unabhängig) 0,28 statt 0,16.
- Österreich hat keine offenen kleinräumigen Alters- oder Haushaltsdaten. Die Lage der Haushaltstypen ist aus Freiburg übertragen und wirkt kaum: Der Anteil unter 15 Jahren liegt in allen Innsbrucker Stadtteilen bei 10–13 %. Laut Stadtstatistik ist er im Zentrum deutlich niedriger als zum Beispiel im Olympischen Dorf.
- Wohnungen je Gebäude gegen OSM `building:flats` (87 Gebäude in Innsbruck): Rangkorrelation 0,39. Mittlere Häuser bekommen zu viele Wohnungen, große Wohnanlagen zu wenige.

**Ansichten ohne Raster.**
- Bevölkerung: je Gebäude (Einwohner, Haushalte mit Kindern, Alleinlebende, Altersanteile).
- Erreichbarkeit: Isochronen vom gewählten Gebäude aus, mit d3-contour aus den Reisezeiten zwischen den Zellen und dem letzten Stück zu Fuß bzw. mit dem Verkehrsmittel.

## Neu bauen

Die Werkzeuge sind das Python-Paket `stadtsim/`. Alles, was an einer Stadt besonders ist, steht im Stadtordner `staedte/<stadt>/`, nicht im Code:

| Datei | Inhalt |
|---|---|
| `stadt.toml` | Stadtprofil: Gebiet, Datenquellen, Klassen der Landnutzung, Verkehrsparameter, Kartenausschnitt |
| `texte.toml` | handgeschriebene Texte und Beschriftungen (Nachbargemeinden, Zählstellen) |
| `zaehlstellen.toml` | Verkehrszählstellen mit Jahreswerten und Lage |
| `inhalte.json` | handgezeichnete Flächen, Punkte und Barrieren mit Texten |
| `daten/` | aufbereitete Zwischenergebnisse (im Repo) |
| `roh/` | Rohdaten (nicht im Repo, werden bei Bedarf geladen) |
| `manifest.json` | Prüfsummen aller Ein- und Ausgaben je Schritt, Datenstand, Commit |
| `pruefwerte.json` | Prüfwerte (R², Inseln je Kategorie …) als Regressionstest |

Allgemeine Vorgaben (Bauform-Schwellen, Straßenklassen) stehen in `staedte/_vorgaben.toml`. Das Stadtprofil kann jeden Wert überschreiben.

### Weitere Städte

Eine neue Stadt braucht nur ein kurzes Profil: Name, die OSM-Relation der Kernstadt und den OSM-Auszug. Beispiele sind `staedte/salzburg/stadt.toml` und `staedte/freiburg/stadt.toml`. Alles Übrige kommt aus Datenadaptern, die in fester Reihenfolge die beste verfügbare Quelle wählen. Jede Quelle trägt eine Stufe: A = lokal/amtlich, B = national, C = global.

| Ebene | Quellen in Vorrang-Reihenfolge |
|---|---|
| Grenzen | Datei im Repo → OSM-Verwaltungsgrenzen (Kernstadt, Nachbargemeinden, Stadtteile) |
| Landnutzung | tiris-Realnutzung (Tirol) → Baublöcke aus dem OSM-Straßennetz mit OSM-Nutzung |
| Gebäude und Höhen | tiris (Laserscan) → Overture Maps → OSM; fehlende Höhen aus der Grundfläche geschätzt |
| Einwohner, Beschäftigte | Statistik Austria (AT) → OSM `population` |
| Verkehrsmodell | kalibriert an Zählstellen → sonst Faktoren aus Innsbruck übertragen (nur Größenordnung) |

`python -m stadtsim guete <stadt>` schreibt die Gütetabelle `staedte/<stadt>/GUETE.md`: Quelle, Stufe und Güte jeder Ebene. Wie gut der globale Rückfall ist, zeigt ein Test in Innsbruck. Dort wurde nur mit OSM, Overture und ohne Widmung gerechnet und mit den amtlichen tiris-Daten verglichen (`python -m stadtsim.vergleich`, Ergebnis in `staedte/innsbruck/daten/vergleich_osm_rueckfall.json`):
- 75 % der Fläche gleich eingeordnet
- Wohnen IoU 0,77, Gewerbe 0,55, Konsum 0,43, Erholung 0,43, Bildung 0,29
- Bauform 52 %

Alle Längen, Flächen und Abstände werden in Metern im UTM-System der Stadt gerechnet (Innsbruck: Zone 32N, EPSG:32632). Ausgegeben wird in Länge/Breite (WGS 84). Nur das Heatmap-Raster liegt im Gradnetz, weil die Karte es so darüberlegt.

```bash
pip install -r requirements.txt               # Python ≥ 3.11; für die Erreichbarkeit zusätzlich Java 21
python -m stadtsim bauen innsbruck            # lädt fehlende Rohdaten, rechnet alle Schritte mit geänderten Eingaben
python -m stadtsim pruefen innsbruck          # Prüfwerte gegen pruefwerte.json
python -m stadtsim schritte innsbruck         # Schritte mit Ein- und Ausgaben
python -m stadtsim bauen innsbruck --nur seite  # nur die Karte (z. B. nach Änderungen an stadtsim/vorlage.html)
python -m pytest tests                        # Regressionstests (ohne Rohdaten)
```

Ein Schritt läuft nur, wenn sich eine Eingabe, das Stadtprofil oder sein Code geändert hat (Prüfsummen im Manifest). Fehlen Rohdaten, die sich nicht automatisch laden lassen, bleibt die vorhandene Ausgabe stehen. Das betrifft die Zähl-XLSX und die Rohdateien der Widmung.

| Schritt | Eingaben | Ausgabe |
|---|---|---|
| `osm_laden`, `tiris_landnutzung`, `tiris_gebaeude` | BBBike, tiris-FeatureServer | `roh/` |
| `osm` | OSM-Auszug | `roh/osm/bld.json`, `poi.json`, `lu.json` |
| `orte` | OSM-Auszug | `daten/orte.json` |
| `widmung` | tiris-Flächenwidmung | `daten/widmung.geojson` |
| `osm_strassen`, `osm_barrieren` | OSM-Auszug | `roh/strassen.json`, `roh/barrieren.json` |
| `tagesgang`, `zaehlstellen` | Zähl-XLSX, Straßen mit Nummer | `daten/profiles.json`, `traffic.json` |
| `lines` | Autobahnen, Bahn (ohne Tunnel) und Inn, auf die Gemeinden zugeschnitten | `daten/lines.geojson` |
| `heat` | OSM, Widmung | `daten/heat.json` |
| `verkehr` | OSM, Zählstellen, Gemeindestatistik | `daten/netz.json` |
| `doerfer` | Nachbargemeinden (Overpass-Export, im Repo), OSM | `daten/doerfer.json` |
| `bloecke`, `inseln` | tiris, OSM, Widmung, Netz | `daten/bloecke.geojson`, `flaechen.json`, `flaechen_wohnen.json` |
| `gtfs_laden:vvt` | `quellen.gtfs_url` (Release-Asset) | `roh/gtfs/vvt.zip` |
| `erreichbarkeit` | OSM-Auszug, Inseln, Fahrpläne (falls vorhanden) | `daten/erreichbarkeit.json` |
| `seite` | alle `daten/`, `stadtsim/vorlage.html` | `index.html` |

## Deployment

Jeder Push auf `main` veröffentlicht `index.html` über GitHub Actions auf GitHub Pages (`.github/workflows/pages.yml`).
