# Gütetabelle Freiburg

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | OSM | C | 20 Gemeinden, 20 Stadtteile |
| Landnutzung (Inseln) | OpenStreetMap: Baublöcke aus dem Straßennetz, Nutzung aus landuse/leisure/Gebäuden | C | Rückfall in Innsbruck gegen amtliche Daten geprüft: 76% der Fläche gleich; IoU wohnen 0.77, gewerbe 0.56, konsum 0.53, bildung 0.29, erholung 0.43, barriere 0.95 |
| Gebäude und Höhen | Overture Maps Buildings, Release 2026-11-18.0 | C | 208805 Gebäude, Höhe bekannt bei 20% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | – | – | keine; Konsum nur über die Geschäftsdichte erkannt |
| Einwohner, Beschäftigte | OSM population=* | C | 5 von 20 Gemeinden (ohne Breisach am Rhein, Merdingen, Glottertal, Münstertal/Schwarzwald, Oberried, Schallstadt, Bollschweil, Ebringen, Au, Merzhausen, Horben, Gottenheim, Bad Krozingen, Gundelfingen, Vörstetten) |
| Bevölkerung 100-m-Raster | Statistisches Bundesamt (Destatis) (2022-05-15) | A | 351444 Einwohner im Raster, -0.01 % gegen die Gemeindezahlen |
| Alter, Geschlecht | Zensus 2022, Gemeinde (getrennt) und 100-m-Gitter (5er-Gruppen) | A | 20 Gemeinden |
| Haushalte (DE) | Zensus 2022, Größe und Typ je Gemeinde, Größe je 100-m-Zelle | A | 20 Gemeinden |
| Wohnungen und Einwohner je Gebäude | Raster dasymetrisch nach Wohn-BGF verteilt (OSM-Typ, Adressen, Inselnutzung), Zensus-Gebäudeklassen je Zelle | A/L | 179333 Wohnungen (Soll 177773) in 54461 Gebäuden; Gebäude 1/2/3+ 27588/9380/17493, Zensus 24848/8000/16991 |
| Synthetische Bevölkerung | iterative Haushaltsbildung nach Gargiulo et al. 2010 aus den Randverteilungen, Seed 1 | L | 351492 Personen, 167905 Haushalte, 8498 in Anstalten; Abweichung Alter×Geschlecht 0.00 %, Haushaltsgrößen 0.14 %, Personen je Gebäude 7.5 %, je 100-m-Zelle 0.4 % |
| Bekannte Schwäche | Haushaltstypen | – | Wohngemeinschaften sind in Universitätsstädten unterschätzt (P(Typ | Größe) bundesweit geschätzt; Berlin: 1,7 % statt 4,3 % der Haushalte); Anstaltsbewohner sind bis Phase G nach dem Restbedarf des Rasters auf Wohngebäude verteilt, nicht auf Heime |
| Betriebe | OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche (Betriebssynthese nach Le et al. 2016) | L/S | 14642 Betriebe (7862 aus OSM), 160850 Arbeitsplätze; Arbeitsplätze geschätzt (keine offenen Daten am Arbeitsort); Branchenmix weicht 9.9 % vom Landesmix ab |
| Bekannte Schwäche | Arbeitsplätze DE | – | Beschäftigte am Arbeitsort sind für Deutschland nicht offen abrufbar (Bundesagentur für Arbeit blockt automatische Abrufe); geschätzt aus den Erwerbstätigen am Wohnort. Einpendler von außerhalb und damit die Zentralität der Kernstadt sind unterschätzt |
| Erwerbsstatus und Jobvergabe | Erwerbsquoten nach Alter × Geschlecht, auf die amtliche Zahl je Gemeinde skaliert; doppelt beschränktes Gravitationsmodell der Pendler (Furness) | B/L | 161421 Erwerbstätige (Abweichung 0.5 %), Arbeitsweg Median 4.01 km, 23440 Arbeitsplätze durch Einpendler von außerhalb |
| Verkehrsmittelwahl | verschachteltes Logit (Fahrzeug je Tour, Gehen/Öffis/Mitfahren je Weg) auf R5-Reisezeiten | S/L | Modal Split (Wege der Einwohner) rad 40 %, auto 30 %, fuss 16 %, mitfahrer 13 %, oev 1 %; Pkw je 1 000 Einwohner 373 (Annahme); Konstanten geschätzt, noch nicht an einem amtlichen Modal Split der Stadt geprüft |
| Verkehrssimulation (Kfz) | Warteschlangenmodell im Rust-Kern auf dem OSM-Netz, Routen im Gleichgewicht (MSA); Nachfrage aus den Tagesplänen, Regionalverkehr des Umlands, Wirtschaftsverkehr (Touren der Betriebe), Durchgangsverkehr aus Kordonzählstellen | L | keine Zählstellen zur Prüfung; 557625 Fahrten, 7604576 Fz-km, mittlere Geschwindigkeit 19.5 km/h |
| Wirtschaftsverkehr (Pkw, Lieferwagen) | Tourenmodell nach WIVER, Fahrten je Arbeitsplatz nach Branche (Größenordnung KiD 2010) | S/L | 23330 Touren, 83062 Fahrten (0.516 je Arbeitsplatz); Raten je Branche angenommen, nicht an einer Erhebung der Stadt geprüft |
| Lkw-Lieferverkehr | Güterströme der Betriebe (Schritt wirtschaft) × Tonnen je Euro (Straßengüterverkehrsstatistik, Input-Output-Tabelle); Zuladung und Leerfahrten angenommen | B/L | 12.5 Mio. t im Jahr, 7552 Lkw-Fahrten je Werktag |
| Wirtschaft: Umsätze und Bilanzen | Konsum der Haushalte und Gäste über die Besuche der Tagespläne (VGR-Konsum je Kopf), Bilanz je Betrieb nach Input-Output-Tabelle 2021 und VGR 2025, Lieferketten nach FLQ | C | Kennzahlen aus Österreich übertragen; Prüfung gegen die Gesamtrechnung (Produktionswert simuliert / Arbeitsplätze × Produktionswert je Arbeitsplatz) für die vom Konsum bestimmten Abteilungen: 45 0.37, 47 0.88, 55 0.21, 56 1.48; übrige Branchen per Konstruktion 1. 1001 von 14642 Betrieben mit Verlust |
| Touristenverkehr (Pkw) | Gäste und Ankünfte: Stadt Freiburg, Gemeinderatsvorlage Tourismus 2025 (Abgrenzung unklar); Ankünfte geschätzt; Verhalten (Pkw-Anteil, Ausflüge, Tagesgäste) angenommen | A/S | 4137 Gäste je Nacht, 2301 Ankünfte je Tag, 3174 Pkw-Fahrten (Anreise 429, Ausflüge 517, Tagesgäste 642) |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | C | nicht kalibriert: keine Zählstellen; Faktoren aus Innsbruck übertragen (nur Größenordnung) |
| Bekannte Schwäche | OSM-Rückfall | – | 5 Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang |
| Erreichbarkeit | R5 auf OSM-Netz | C | 828 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR; ohne Öffis (kein Fahrplan) |
