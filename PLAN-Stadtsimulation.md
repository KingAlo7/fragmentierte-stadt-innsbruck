# Plan: Stadtsimulator auf echten Daten

Stand: 15.12.2026 · Fassung 2 (ersetzt den Plan „Von der Innsbruck-Karte zur allgemeinen Stadtsimulation“; dieser liegt in der Git-Geschichte)

## 1. Ziel

Ein **agentenbasierter Stadtsimulator**, der in der Breite der Simulation mit *Cities: Skylines II* vergleichbar ist, aber auf **echten Daten** einer echten Stadt läuft:

1. **Alles wird simuliert, nichts nur geschätzt.** Ausnahmen gibt es nur, wo es unmöglich ist. Jede Person, jeder Haushalt, jede Wohnung, jeder Betrieb ist ein Agent, auch der kleine Laden ums Eck. Kennzahlen wie Verkehr, Umsätze, Bodenwerte, Lärm oder Auslastung entstehen aus dem Verhalten der Agenten.
2. **Echte Daten zuerst, bewährte Modelle als Rückfall.** Wo es offene Daten gibt, kommen sie hinein, möglichst fein: Bevölkerung bis zum Gebäude, Altersverteilung, Haushalte, Betriebe, Fahrpläne, Preise. Wo nicht, gilt ein in der Forschung bewährtes Modell mit Literaturangabe. Wo selbst das fehlt, gilt eine Spielmechanik nach dem Vorbild von *Cities: Skylines II*, ausdrücklich so gekennzeichnet.
3. **Jede Zahl hat eine Herkunft.** Gemessen, amtlich, aus Daten synthetisiert, simuliert (mit welchem Modell) oder Spielmechanik. Das bleibt aus Phase 0–2 erhalten und wird ausgebaut.
4. **Die Oberfläche ist ein vielseitiges Analysewerkzeug.** Sie hat Infoansichten zu jedem Teilsystem, einen Inspektor für jedes Gebäude, jeden Agenten und jeden Betrieb, Zeitsteuerung und Szenarienvergleich, konzeptionell wie die Infoansichten von *Cities: Skylines II*. 3D-Grafik, Texturen und Spielinteraktion (bauen, Zonen malen) kommen später.
5. **Beliebige Städte.** Die Stadt kommt aus einem Profil, wie in Phase 1. Innsbruck bleibt Referenzstadt, weil dort die besten Daten zum Prüfen liegen.

Die „fragmentierte Stadt“ nach Borsdorf ist nur noch **eine Auswertung unter vielen** (Inseln, Barrieren), nicht mehr der Zweck des Projekts. Deshalb bekommt das Repo einen neuen Namen (Abschnitt 8).

## 2. Was schon steht (Phase 0–2)

| Baustein | Stand |
|---|---|
| Stadtprofil, Datenadapter mit Herkunft und Gütetabelle | fertig; Innsbruck, Salzburg und Freiburg bauen ohne Codeänderung |
| Gebäude mit Höhe (tiris, Overture, OSM), Baublöcke, Landnutzung, Widmung | fertig |
| Einwohner und Beschäftigte je Gemeinde | fertig (Statistik Austria, OSM) |
| Straßennetz, Fahrpläne (GTFS), Reisezeiten mit R5, Prüfung gegen den Fahrplan | fertig |
| Verkehr als Gravitationsmodell, an 39 Zählwerten kalibriert | fertig. Das Modell wird ersetzt, die Zählstellen dienen dann der Prüfung |
| Reproduzierbarkeit: Manifest mit Prüfsummen, Prüfwerte, feste Releases der Rohdaten | fertig |

Das ist die Datengrundlage („Stadtmodell“) für den Simulator. Der Simulator selbst fehlt noch.

## 3. Architektur

Die Karte als eine HTML-Datei mit eingebetteten Daten reicht nicht mehr. Sie ist heute schon 4,8 MB groß, und für Hunderttausende Agenten mit Tagesabläufen, Firmen und Warenflüssen braucht es eine echte Rechenmaschine und eine App, die Daten nachlädt.

```
staedte/<stadt>/stadt.toml
        │
        ▼
[1] Datenpipeline (Python, heutiges stadtsim)      Rohdaten → Adapter → Stadtmodell
        │   Stadtmodell als GeoParquet/DuckDB: Gebäude, Wohnungen, Netze, Haltestellen,
        │   Randverteilungen (Alter, Haushalte, Branchen …), Herkunft je Wert
        ▼
[2] Synthese (Python)                               Personen, Haushalte, Betriebe, Wohnungen, Jobs
        │   → Startzustand (Parquet)
        ▼
[3] Simulationskern (Rust)                          Agenten, Tagesabläufe, Märkte, Verkehr, Versorgung
        │   Zeitschritte: Minute (Verkehr), Stunde/Tag (Aktivitäten, Handel),
        │   Monat/Jahr (Umzüge, Firmen, Demografie, Bautätigkeit)
        │   deterministisch (Seeds), parallel, Zustand und Zeitreihen als Arrow/Parquet
        ▼
[4] Server (Rust, im Kern)                          liefert Zustand, Zeitreihen und Kacheln an die App,
        │                                           live (WebSocket) oder aus gespeicherten Läufen
        ▼
[5] App (TypeScript: MapLibre + deck.gl)            Infoansichten, Inspektor, Diagramme, Zeitleiste,
                                                    Szenarienvergleich; als Desktop-App (Tauri) oder im Browser
    Veröffentlichung: fertige Läufe als statische Dateien (PMTiles + Parquet) weiter auf GitHub Pages
```

**Warum Rust für den Kern:**
- **Größe:** Innsbruck mit Umland hat etwa 300 000 Personen und 20 000 Betriebe, dazu Millionen Wege am Tag und mehrjährige Läufe für Szenarien. In Python wäre das zu langsam.
- **Python mit Numba** wäre einfacher zu lesen, stößt aber bei verzweigter Agentenlogik an Grenzen.
- **MATSim (Java)** kann nur Mobilität. Für Wirtschaft, Wohnungsmarkt und Versorgung bräuchte es daneben ein zweites System.
- **Rust** ist schnell, sicher bei Parallelität und gut reproduzierbar. Es läuft auch im Browser (WebAssembly) und passt zu späterer 3D-Grafik (Bevy oder Three.js).
- **Der Preis:** Rust ist schwerer zu lesen. Deshalb bleiben Modelle und Parameter in lesbaren Dateien (TOML), und jedes Modul hat eine Methodenbeschreibung.

**MATSim bleibt Vergleich:** Der eigene Verkehrsteil (mesoskopisch, Warteschlangen wie die MATSim-QSim) wird an Zählstellen und, wo möglich, an MATSim geprüft.

**Datenmodell als Vertrag:** Pipeline, Kern und App sprechen über ein festes Schema (Parquet-Tabellen mit Version). So kann jeder Teil getrennt wachsen.

## 4. Simulationsmodule

Jedes Modul nennt, womit es gespeist wird, nach Stufe: **A** amtlich/lokal, **B** national, **C** global, **L** Literaturmodell, **S** Spielmechanik nach *Cities: Skylines II*. Dazu kommt, woran es geprüft wird.

### 4.1 Gebäude und Wohnungen
- **Gebäude:** Grundfläche, Höhe, Geschoße, Nutzung (heute schon).
- **Wohnungen je Gebäude:** aus der Wohnnutzfläche und typischen Wohnungsgrößen je Bauform (L), angepasst an Wohnungszahlen je Gemeinde (B: Statistik Austria). Das Gebäude- und Wohnungsregister (GWR) hätte die echten Werte, ist aber nicht frei; ein Zugang nach § 7 GWR-Gesetz wäre zu prüfen. In Deutschland liefert der Zensus 2022 Wohnungen und Gebäude im 100-m-Gitter (B).
- **Baujahr, Heizungsart, Energiekennzahl:** Zensus 2022 (DE, 100 m), sonst Gemeindewerte plus Literatur (L).
- **Prüfung:** Wohnungszahlen je Gemeinde und je 100-m-Zelle.

### 4.2 Bevölkerung und Haushalte (bis zum Gebäude)
- **Randverteilungen:**
  - Einwohner im 100-m-Raster (B: Statistik Austria, offen, CC BY 4.0, jährlich).
  - Alter und Geschlecht je Gemeinde (B) bzw. im 1-km-Raster (Eurostat-Zensusraster).
  - Haushaltsgrößen und Familienformen je Gemeinde (B).
  - Deutschland: Zensus-Gitter mit Alter und Haushalten.
- **Synthese:** Haushalte und Personen per IPF bzw. kombinatorischer Optimierung, angepasst an Gemeinde- und Rasterränder (L: z. B. Ramadan/Sisiopiku; Sun/Erath für Bayes-Netze). Verteilung auf Wohnungen im Gebäude nach Wohnfläche (dasymetrisch).
- **Merkmale je Person:** Alter, Geschlecht, Bildung, Erwerbsstatus, Einkommen (Einkommensverteilung je Bezirk, B), Führerschein, Pkw-Besitz (Kfz-Bestand je Gemeinde, A: Land Tirol).
- **Prüfung:** gegen 100-m-Raster und Gemeindetabellen, die nicht zur Anpassung dienten.

### 4.3 Betriebe und Arbeitsmarkt
- **Jeder Betrieb ein Agent:**
  - Anzahl und Beschäftigte je Gemeinde und Branche (B: Arbeitsstättenzählung, ÖNACE).
  - Lage aus OSM-POIs: jeder Laden, jedes Lokal, jede Werkstatt, jedes Büro als Anker. Der Rest wird auf Gewerbe- und Mischgebäude nach Fläche verteilt (L: Synthese von Betrieben wie bei SimMobility, Le et al.).
- **Merkmale:** Branche, Größe, Fläche, Öffnungszeiten (OSM `opening_hours`), Umsatz, Löhne (Lohnstatistik je Branche, B).
- **Jobvergabe:** Personen bekommen Arbeitsplätze, doppelt beschränkt. Die Pendlermatrix zwischen Gemeinden (B) gibt die Ströme vor, innerhalb der Gemeinden entscheiden Distanz bzw. Reisezeit.
- **Prüfung:** Beschäftigte je Gemeinde und Branche, Pendlerströme.

### 4.4 Tagesabläufe und Mobilität
- **Aktivitätenketten** je Person: Wohnen, Arbeit, Ausbildung, Einkauf, Erledigung, Freizeit, Besuch.
  - Wenn zugänglich: aus „Österreich unterwegs“ (B, auf Antrag).
  - Sonst aus der MiD (DE) bzw. Literatur (L).
- **Wahl von Ziel und Verkehrsmittel:** Logit-Modelle (L) mit den Reisezeiten aus R5 (Fuß, Rad, Auto, Öffis nach echtem Fahrplan).
- **Verkehrsfluss:** mesoskopische Simulation von Auto, Rad und Fuß auf dem OSM-Netz. Öffis fahren nach GTFS mit Kapazität der Fahrzeuge, Parken wird mitsimuliert.
- **Lieferverkehr:** aus den Warenflüssen (4.5).
- **Touristen** als eigene Agenten aus den Nächtigungen je Gemeinde (A: Land Tirol). In Innsbruck ist das wichtig.
- **Prüfung:** an Zählstellen (39 Werte, jetzt nur noch Prüfung), am Modal Split und an Fahrgastzahlen, wo verfügbar.

### 4.5 Wirtschaftskreislauf
- **Haushalte kaufen ein:** Ausgaben nach der Konsumerhebung (B), aufgeteilt auf Güterarten. Wo eingekauft wird, entscheidet der Tagesablauf: Wer an einem Laden vorbeikommt, kann dort kaufen. Daraus entstehen der Umsatz und die Kundschaft jedes einzelnen Ladens.
- **Betriebe untereinander:** Vorleistungen nach der Input-Output-Tabelle (B: Statistik Austria). Das ergibt regionale Lieferketten wie die Ressourcen in *Cities: Skylines II*. Einfuhr und Ausfuhr laufen über den Gebietsrand.
- **Betriebe rechnen:** Umsatz minus Löhne, Miete und Vorleistungen. Auf Dauer unrentable Betriebe schließen, wo Nachfrage ist, entstehen neue (L: Firmendemografie, z. B. Maoh).
- **Gemeindehaushalt:** Steuern und Abgaben bzw. Ausgaben je Gemeinde (B: offene Gemeindefinanzen). Das ersetzt das Spielbudget.
- **Prüfung:** Umsatz je Branche und Gemeinde, wo veröffentlicht; Plausibilität gegen die regionale Gesamtrechnung.

### 4.6 Wohnungsmarkt und Bodenwert
- **Preise und Mieten:** Immobilien-Durchschnittspreise je Gemeinde (B), dazu ein hedonisches Modell nach Lage, Erreichbarkeit, Lärm, Grün und Bauform (L).
- **Bodenwert:** breitet sich über das Netz aus (S: Spillover wie in *Cities: Skylines II*), wird aber an Preisdaten angepasst.
- **Umzüge:** Haushalte ziehen um bei Haushaltsänderung, Jobwechsel oder Mieterhöhung. Die Wahl der neuen Wohnung erfolgt per Logit (L: UrbanSim, SILO). Leerstand wird mitgeführt.
- **Prüfung:** Preisniveau je Gemeinde, Umzugsraten (B: Wanderungsstatistik).

### 4.7 Demografie über die Jahre
- **Ereignisse:** Geburt, Altern, Tod, Auszug, Partnerschaft, Trennung, Zu- und Wegzug.
- **Raten:** Sterbetafeln und Fertilitätsraten nach Alter (B, offen), Wanderung je Gemeinde (B) (L: demografische Mikrosimulation).
- **Prüfung:** Rückrechnung über bekannte Jahre, etwa 2021 → 2025 gegen die Bevölkerungsstatistik.

### 4.8 Öffentliche Dienste
- **Einrichtungen:**
  - Kindergärten, Schulen (Schulstandorte und Schülerzahlen, A/B)
  - Hochschulen
  - Ärzte, Apotheken, Spitäler (OSM, Bettenzahlen B)
  - Polizei, Feuerwehr, Rettung, Post, Müllabfuhr
- **Nutzung:** Die Agenten nutzen sie, das ergibt Auslastung und Wartezeiten.
- **Einsätze:** Die Einsatzzeit von Feuerwehr und Rettung kommt aus dem Netz.
- **Prüfung:** Kapazitäten und Auslastung, wo veröffentlicht.

### 4.9 Versorgung: Strom, Wärme, Wasser, Abwasser, Müll
- **Verbrauch je Gebäude:** nach Nutzung, Fläche und Baujahr (L: Energiekennzahlen) sowie Tagesgang aus den Aktivitäten der Agenten.
- **Netze:** aus OSM (Stromleitungen, Umspannwerke), wo vorhanden; sonst schematisch.
- **Prüfung:** Jahresverbrauch je Gemeinde (B: Energiestatistik), wo verfügbar.

### 4.10 Umwelt
- **Lärm:** aus dem simulierten Verkehr (L: CNOSSOS-EU, vereinfacht), geprüft an den amtlichen Lärmkarten (A: Umweltbundesamt).
- **Luft:** Emissionen aus Verkehr und Heizen, einfache Ausbreitung (L), geprüft an Messstationen des Landes (A).
- **Grünflächen und Hitze** (später).

### 4.11 Wohlbefinden
- **Zufriedenheit** je Agent aus Wohnung, Weg zur Arbeit, Einkommen, Lärm, Grün, Versorgung und Diensten (S/L: wie das Glück in *Cities: Skylines II*, mit Gewichten aus der Lebensqualitätsforschung).
- **Rückwirkung:** Sie wirkt auf Umzüge.
- **Wichtig:** Das ist ausdrücklich ein Modell; es lässt sich nicht messen.

### 4.12 Was bewusst nicht oder spät kommt
- **Kriminalität:** Daten gibt es nur je Bezirk, das Risiko von Fehldeutungen ist hoch. Also spät und nur grob.
- **Wetter, Saisonen:** später.
- **Bauen durch Spieler, Zonen malen, 3D-Grafik:** später (Abschnitt 6).

## 5. Oberfläche (Analysewerkzeug)

Die App wächst mit jeder Phase mit, statt am Ende in einem Block zu kommen.

- **Stadtwahl:** Start und Wechsel zwischen den Städten.
- **Infoansichten** wie in *Cities: Skylines II*, je Teilsystem eine Karte mit Legende und Kennzahlen:
  - Bevölkerung (Dichte bis zum Gebäude, Alter, Haushalte, Einkommen)
  - Wohnen (Preise, Leerstand, Überbelag)
  - Arbeit (Jobs, Pendeln), Betriebe (Branchen, Umsatz, Kundschaft)
  - Verkehr (Fluss, Stau, Öffi-Auslastung), Erreichbarkeit
  - Bodenwert, Dienste (Abdeckung, Auslastung), Versorgung, Lärm, Luft, Wohlbefinden
  - Inseln der fragmentierten Stadt
- **Inspektor:**
  - Klick auf ein Gebäude: Wohnungen, Haushalte, Betriebe, Verbrauch.
  - Klick auf einen Haushalt oder eine Person: Merkmale und Tagesablauf auf der Karte.
  - Klick auf einen Betrieb: Kundschaft, Lieferanten, Bilanz.
- **Zeit:** Uhrzeit abspielen (Verkehr als Partikel echter Agenten), Tage, Jahre, Zeitreihen-Diagramme.
- **Szenarien:** Etwas ändern (neue Linie, Sperre, Wohnanlage, Laden zu) und den Lauf vergleichen, als Differenzkarte und Kennzahlen mit Spannweite aus mehreren Läufen.
- **Herkunft überall:** Jede Zahl zeigt per Symbol ihre Stufe (A/B/C/L/S) und ist anklickbar bis zur Quelle.

## 6. Phasen (neu)

Fertig sind Phase 0 (Umbau), 1 (Datenadapter, Teststädte) und 2 (echte Reisezeiten; Echtzeit fehlt, kein offener Feed), dazu Phase A (Architektur, 15.12.2026) und Phase B (Bevölkerung, 15.12.2026; Ergebnis im README, Abschnitt „Synthetische Bevölkerung“) und Phase C (Betriebe und Arbeitsmarkt, 16.12.2026; README, Abschnitt „Betriebe und Arbeitsmarkt“), Phase D (Tagesabläufe und Verkehr, 16./17.12.2026), Phase E (Wirtschaftskreislauf, 17.12.2026) und Phase F (Wohnungsmarkt, Bodenwert, Umzüge, 17.12.2026; README, Abschnitt „Wohnungsmarkt“).

| Phase | Inhalt | Fertig, wenn … | Aufwand (grob) |
|---|---|---|---|
| **A Umbau der Architektur** | neuer Name; Schema des Stadtmodells (Parquet); Rust-Kern als Gerüst (Zeitschleife, Zufall mit Seed, Zustand speichern); Server; App-Gerüst mit Stadtwahl und den heutigen Ansichten | Innsbruck, Salzburg und Freiburg laufen in der neuen App mit allen heutigen Ebenen | 3–4 Wochen |
| **B Gebäude, Wohnungen, Bevölkerung** | Adapter 100-m-Raster (AT) und Zensus-Gitter (DE); Wohnungen je Gebäude; synthetische Haushalte und Personen bis zum Gebäude | Abweichung zu Gemeinde und Raster < 2 %; Infoansicht Bevölkerung und Inspektor Gebäude/Haushalt | 4 Wochen |
| **C Betriebe und Arbeitsmarkt** | jeder Betrieb ein Agent (OSM-Anker + Arbeitsstättenzählung); Jobvergabe mit Pendlermatrix | Beschäftigte je Gemeinde und Branche getroffen; Infoansicht Arbeit/Betriebe | 3–4 Wochen |
| **D Tagesabläufe und Verkehr** | Aktivitätenketten, Ziel- und Moduswahl, mesoskopischer Verkehr, Öffis mit Kapazität, Touristen | Zählstellen ohne Anpassung mindestens so gut wie heute (R² ≥ 0,78); Partikel = echte Agenten | 6–8 Wochen |
| **E Wirtschaftskreislauf** | Einkäufe, Umsätze je Betrieb, Vorleistungen nach Input-Output-Tabelle, Lieferverkehr, Gemeindehaushalt | Branchenumsätze plausibel gegen die Gesamtrechnung; Inspektor Betrieb mit Bilanz | 6 Wochen |
| **F Wohnungsmarkt, Bodenwert, Umzüge** | hedonische Preise, Bodenwert, Umzugsentscheidungen | Preisniveau je Gemeinde getroffen; Umzugsraten plausibel | 4 Wochen |
| **G Dienste, Versorgung, Umwelt** | Schulen, Gesundheit, Einsatzkräfte; Strom, Wärme, Wasser; Lärm und Luft | Lärm gegen amtliche Lärmkarten geprüft; Infoansichten je Teilsystem | 6–8 Wochen |
| **H Langfristdynamik** | Demografie über Jahre, Firmengründungen und -schließungen, Bautätigkeit, Wohlbefinden | Rückrechnung 2021→2025 gegen die Statistik | 6 Wochen |
| **I Szenarien und Unsicherheit** | Szenarieneditor, Mehrfachläufe, Spannweiten, Sensitivität | 3 Beispielszenarien mit Spannweiten | 4 Wochen |
| **J Spielebene (später)** | 3D (Bevy oder Three.js), Bauen, Zonen, Texturen | – | offen |

Zusammen sind das grob **12–15 Monate** Arbeit. Das ist eine ehrliche Größenordnung für die Breite von *Cities: Skylines II* auf echten Daten. Jede Phase liefert für sich etwas Nutzbares.

## 7. Daten: was es gibt und was beantragt werden muss

**Offen und direkt nutzbar:**

| Daten | Quelle |
|---|---|
| Einwohner im 100-m-Raster | Statistik Austria, CC BY 4.0, jährlich |
| Gemeindetabellen: Bevölkerung, Alter, Haushalte, Erwerbstätige, Arbeitsstätten, Pendler (zum Teil Raster 250 m – 1 km) | Statistik Austria (open.data) |
| Sterbetafeln, Fertilität, Wanderung | Statistik Austria |
| Input-Output-Tabelle, Konsumerhebung, Lohnstatistik | Statistik Austria |
| Immobilien-Durchschnittspreise je Gemeinde | Statistik Austria; Weitergabe nur unverändert und mit Quellenangabe |
| Kfz-Bestand und Nächtigungen je Gemeinde | Land Tirol |
| Realnutzung, Gebäude, Widmung | tiris |
| Zensus 2022 im 100-m-Gitter (DE: Bevölkerung, Haushalte, Gebäude, Wohnungen, Miete, Heizung) | Destatis |
| Gebäude, POIs, Netze | OSM, Overture |
| Fahrpläne | Mobilitätsverbünde (Konto, hast du) |
| Lärmkarten | Umweltbundesamt |
| Luftmessstationen | Land Tirol |

**Nur auf Antrag** (lange Vorlaufzeit; nur du kannst beantragen):
- **„Österreich unterwegs“:** Tagesabläufe, für Phase D sehr wichtig.
- **Pendlermatrix und Raster in voller Auflösung:** Statistik Austria, zum Teil kostenpflichtig.
- **Gebäude- und Wohnungsregister:** Zugang nach § 7 GWR-Gesetz zu prüfen.
- **Echtzeit-Fahrdaten:** IVB bzw. VVT (bewusst nicht angefragt).

**Gibt es nicht offen:**
- Umsätze einzelner Betriebe
- Verbrauch einzelner Gebäude
- Kriminalität kleinräumig

Hier helfen nur Modelle (L) mit Prüfung gegen Summen.

## 8. Entscheidungen (15.12.2026)

- **Name:** Das Repo heißt `stadtsim`.
- **Simulationskern:** Rust.
- **App:** im Browser mit lokalem Server (Rust); später als Desktop-App (Tauri) verpackbar. Fertige Läufe bleiben statisch auf GitHub Pages.

### Hintergrund zum Namen

Der Repo-Name „fragmentierte-stadt-innsbruck“ passt nicht mehr. Das Python-Paket heißt schon `stadtsim`. Vorschlag: Das Repo heißt ebenfalls **`stadtsim`**, der Rust-Kern `stadtsim-kern`, die App `stadtsim-app`. GitHub leitet die alte Adresse nach einer Umbenennung weiter. Die GitHub-Pages-Adresse ändert sich allerdings.

## 9. Grundsätze für Forschung (bleiben)

- **Reproduzierbarkeit:** Manifest, Prüfsummen, feste Seeds, eingefrorene Rohdaten (Releases), ein Befehl rechnet alles neu.
- **Getrennte Prüfdaten:** Was zum Anpassen dient, dient nicht zum Prüfen.
- **Spannweiten statt Punktwerte:** Mehrfachläufe mit verschiedenen Seeds.
- **Gütetabelle je Stadt und Modul**, mit Stufe A/B/C/L/S.
- **Methodenbeschreibung je Modul** mit Literatur; sie wächst mit und ist später Grundlage für eine Arbeit.

## 10. Risiken

- **Umfang:** Die Breite von *Cities: Skylines II* ist für ein Einzelprojekt sehr groß. Gegenmittel: Phasen, die je für sich nutzbar sind, und klare Abnahmen.
- **Daten für Tagesabläufe:** Ohne „Österreich unterwegs“ stützt sich Phase D auf Literatur und deutsche Daten. Der Antrag lohnt sich früh.
- **Prüfbarkeit:** Wirtschaft, Wohlbefinden und Versorgung lassen sich nur grob prüfen. Sie werden als L bzw. S gekennzeichnet, nicht als Messung verkauft.
- **Rust:** Rust bringt eine neue Sprache ins Projekt. Abhilfe: lesbare Parameterdateien, Methodenbeschreibungen, Tests je Modul.
- **Rechenzeit:** Ein ganzes Jahr mit allen Agenten dauert Stunden. Deshalb gibt es Stichproben für schnelle Läufe und vorberechnete Ergebnisse für die Veröffentlichung.
