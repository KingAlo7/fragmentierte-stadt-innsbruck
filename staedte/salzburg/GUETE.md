# Gütetabelle Salzburg

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | OSM | C | 9 Gemeinden, 27 Stadtteile |
| Landnutzung (Inseln) | OpenStreetMap: Baublöcke aus dem Straßennetz, Nutzung aus landuse/leisure/Gebäuden | C | Rückfall in Innsbruck gegen amtliche Daten geprüft: 76% der Fläche gleich; IoU wohnen 0.77, gewerbe 0.56, konsum 0.53, bildung 0.29, erholung 0.43, barriere 0.95 |
| Gebäude und Höhen | Overture Maps Buildings, Release 2026-11-18.0 | C | 82706 Gebäude, Höhe bekannt bei 55% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | – | – | keine; Konsum nur über die Geschäftsdichte erkannt |
| Einwohner, Beschäftigte | OSM population=*, Statistik Austria | B | 9 von 9 Gemeinden |
| Bevölkerung 100-m-Raster | Statistik Austria (2026-01-01); Statistisches Bundesamt (Destatis) (2022-05-15) | A | 220318 Einwohner im Raster, -0.03 % gegen die Gemeindezahlen |
| Alter × Geschlecht | Statistik Austria, Einzelaltersjahre je Gemeinde | A | 8 Gemeinden |
| Alter, Geschlecht | Zensus 2022, Gemeinde (getrennt) und 100-m-Gitter (5er-Gruppen) | A | 1 Gemeinden |
| Haushalte (AT) | Statistik Austria: Zahl je Gemeinde, Größen aus der Bundesland-Prognose auf die Gemeinde geneigt | B | Methode am Zensus 2022 (3 198 Gemeinden) geprüft: im Median 3,6 % der Haushalte in falscher Größenklasse, Großstädte 5–7 % |
| Haushalte (DE) | Zensus 2022, Größe und Typ je Gemeinde, Größe je 100-m-Zelle | A | 1 Gemeinden |
| Wohnungen und Einwohner je Gebäude | Raster dasymetrisch nach Wohn-BGF verteilt (OSM-Typ, Adressen, Inselnutzung), Zensus-Gebäudeklassen je Zelle | A/L | 124459 Wohnungen (Soll 124266) in 30276 Gebäuden; Kernstadt Gebäude mit 1/2/3+ Wohnungen 8546/2020/6969, Register 8574/2449/7468; Gebäude 1/2/3+ 15705/4286/10285, Zensus 1746/340/872 |
| Synthetische Bevölkerung | iterative Haushaltsbildung nach Gargiulo et al. 2010 aus den Randverteilungen, Seed 1 | L | 220382 Personen, 105640 Haushalte, 5481 in Anstalten; Abweichung Alter×Geschlecht 0.00 %, Haushaltsgrößen 0.02 %, Personen je Gebäude 4.1 %, je 100-m-Zelle 0.6 % |
| Bekannte Schwäche | Haushaltstypen | – | Wohngemeinschaften sind in Universitätsstädten unterschätzt (P(Typ | Größe) bundesweit geschätzt; Berlin: 1,7 % statt 4,3 % der Haushalte); Anstaltsbewohner sind bis Phase G nach dem Restbedarf des Rasters auf Wohngebäude verteilt, nicht auf Heime |
| Betriebe | OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche (Betriebssynthese nach Le et al. 2016) | A/S | 21684 Betriebe (5722 aus OSM), 164749 Arbeitsplätze; Summe je Gemeinde amtlich (Beschäftigte am Arbeitsort), geschätzt für Freilassing; Branchenmix weicht 2.8 % vom Landesmix ab |
| Erwerbsstatus und Jobvergabe | Erwerbsquoten nach Alter × Geschlecht, auf die amtliche Zahl je Gemeinde skaliert; doppelt beschränktes Gravitationsmodell der Pendler (Furness) | B/L | 110658 Erwerbstätige (Abweichung 0.5 %), Arbeitsweg Median 3.27 km, 61483 Arbeitsplätze durch Einpendler von außerhalb; Auspendleranteil je Gemeinde ±0.12 Prozentpunkte zum amtlichen Wert |
| Verkehrsmittelwahl | verschachteltes Logit (Fahrzeug je Tour, Gehen/Öffis/Mitfahren je Weg) auf R5-Reisezeiten | S/L | Modal Split (Wege der Einwohner) auto 27 %, rad 25 %, oev 24 %, fuss 15 %, mitfahrer 9 %; Pkw je 1 000 Einwohner 370 (Annahme); Konstanten geschätzt, noch nicht an einem amtlichen Modal Split der Stadt geprüft |
| Verkehrssimulation (Kfz) | Warteschlangenmodell im Rust-Kern auf dem OSM-Netz, Routen im Gleichgewicht (MSA); Nachfrage aus den Tagesplänen, Regionalverkehr des Umlands, Wirtschaftsverkehr (Touren der Betriebe), Durchgangsverkehr aus Kordonzählstellen | L | keine Zählstellen zur Prüfung; 574916 Fahrten, 5817125 Fz-km, mittlere Geschwindigkeit 29.5 km/h |
| Bekannte Schwäche | Staatsgrenze im Gebiet | – | Freilassing liegt jenseits der Staatsgrenze im Gebiet; die Zielwahl der Bewohner kennt die Grenze nicht, der Verkehr über die Grenzbrücken ist deshalb eher zu hoch (für Pendler und Umland ist der Grenzeffekt berücksichtigt) |
| Wirtschaftsverkehr (Pkw, Lieferwagen) | Tourenmodell nach WIVER, Fahrten je Arbeitsplatz nach Branche (Größenordnung KiD 2010) | S/L | 25686 Touren, 92457 Fahrten (0.561 je Arbeitsplatz); Raten je Branche angenommen, nicht an einer Erhebung der Stadt geprüft |
| Lkw-Lieferverkehr | Güterströme der Betriebe (Schritt wirtschaft) × Tonnen je Euro (Straßengüterverkehrsstatistik, Input-Output-Tabelle); Zuladung und Leerfahrten angenommen | B/L | 12.5 Mio. t im Jahr, 7362 Lkw-Fahrten je Werktag |
| Linienbusse | Fahrplan (GTFS) salzburgverkehr.zip, Stichtag 2027-01-19; Abschnitte zwischen Haltestellen im Netz | A | 4811 Busfahrten im Gebiet, 111601 Abschnitte; zählen wie die Zählstellen zu den Fahrzeugen über 3,5 t |
| Wirtschaft: Umsätze und Bilanzen | Konsum der Haushalte und Gäste über die Besuche der Tagespläne (VGR-Konsum je Kopf), Bilanz je Betrieb nach Input-Output-Tabelle 2021 und VGR 2025, Lieferketten nach FLQ | B/L | Prüfung gegen die Gesamtrechnung (Produktionswert simuliert / Arbeitsplätze × Produktionswert je Arbeitsplatz) für die vom Konsum bestimmten Abteilungen: 45 0.25, 47 0.70, 55 0.21, 56 1.22; übrige Branchen per Konstruktion 1. 1164 von 21684 Betrieben mit Verlust |
| Gemeindefinanzen | Statistik Austria, Gemeindefinanzen (amtlich, 2019); Kommunalsteuer (3 % der Bruttolohnsumme) simuliert | A/L | simulierte Kommunalsteuer 172 Mio. € gegen amtliche Gemeindeabgaben insgesamt 169 Mio. € (2019, einschließlich Grundsteuer und sonstiger Abgaben; die Kommunalsteuer allein ist offen nicht ausgewiesen) |
| Touristenverkehr (Pkw) | Gäste und Ankünfte: Stadt Salzburg, Tourismusstatistik 2025; Verhalten (Pkw-Anteil, Ausflüge, Tagesgäste) angenommen | A/S | 9010 Gäste je Nacht, 5032 Ankünfte je Tag, 6714 Pkw-Fahrten (Anreise 967, Ausflüge 995, Tagesgäste 1395) |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | C | nicht kalibriert: keine Zählstellen; Faktoren aus Innsbruck übertragen (nur Größenordnung) |
| Bekannte Schwäche | OSM-Rückfall | – | 15 Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang |
| Erreichbarkeit | R5 auf OSM-Netz + Fahrplan salzburgverkehr.zip, bahn.zip | A | 753 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR, TRANSIT |
| Prüfung Öffi-Reisezeiten | eigene Auswertung von stop_times.txt gegen R5 | – | 20 von 20 innerhalb ±2 min |
