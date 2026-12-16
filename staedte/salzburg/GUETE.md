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
| Wohnungen und Einwohner je Gebäude | Raster dasymetrisch nach Wohn-BGF verteilt (OSM-Typ, Adressen, Inselnutzung), Zensus-Gebäudeklassen je Zelle | A/L | 124459 Wohnungen (Soll 124266) in 30286 Gebäuden; Kernstadt Gebäude mit 1/2/3+ Wohnungen 8557/2020/6969, Register 8574/2449/7468; Gebäude 1/2/3+ 15716/4285/10285, Zensus 1746/340/872 |
| Synthetische Bevölkerung | iterative Haushaltsbildung nach Gargiulo et al. 2010 aus den Randverteilungen, Seed 1 | L | 220382 Personen, 105640 Haushalte, 5481 in Anstalten; Abweichung Alter×Geschlecht 0.00 %, Haushaltsgrößen 0.02 %, Personen je Gebäude 4.0 %, je 100-m-Zelle 0.6 % |
| Bekannte Schwäche | Haushaltstypen | – | Wohngemeinschaften sind in Universitätsstädten unterschätzt (P(Typ | Größe) bundesweit geschätzt; Berlin: 1,7 % statt 4,3 % der Haushalte); Anstaltsbewohner sind bis Phase G nach dem Restbedarf des Rasters auf Wohngebäude verteilt, nicht auf Heime |
| Betriebe | OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche (Betriebssynthese nach Le et al. 2016) | L/S | 21190 Betriebe (5722 aus OSM), 164749 Arbeitsplätze; Arbeitsplätze geschätzt (keine offenen Daten am Arbeitsort); Branchenmix weicht 2.8 % vom Landesmix ab |
| Bekannte Schwäche | Arbeitsplätze DE | – | Beschäftigte am Arbeitsort sind für Deutschland nicht offen abrufbar (Bundesagentur für Arbeit blockt automatische Abrufe); geschätzt aus den Erwerbstätigen am Wohnort. Einpendler von außerhalb und damit die Zentralität der Kernstadt sind unterschätzt |
| Erwerbsstatus und Jobvergabe | Erwerbsquoten nach Alter × Geschlecht, auf die amtliche Zahl je Gemeinde skaliert; doppelt beschränktes Gravitationsmodell der Pendler (Furness) | B/L | 110658 Erwerbstätige (Abweichung 0.5 %), Arbeitsweg Median 3.28 km, 61483 Arbeitsplätze durch Einpendler von außerhalb; Auspendleranteil je Gemeinde ±0.12 Prozentpunkte zum amtlichen Wert |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | C | nicht kalibriert: keine Zählstellen; Faktoren aus Innsbruck übertragen (nur Größenordnung) |
| Bekannte Schwäche | OSM-Rückfall | – | 15 Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang |
| Erreichbarkeit | R5 auf OSM-Netz | C | 753 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR; ohne Öffis (kein Fahrplan) |
