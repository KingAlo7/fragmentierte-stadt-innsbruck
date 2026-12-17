# Gütetabelle Innsbruck

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | Datei im Repo (amtlich/OSM, von Hand geprüft) | A | 14 Gemeinden, 9 Stadtteile |
| Landnutzung (Inseln) | tiris Realnutzungskartierung (Land Tirol, amtlich, M 1:1000) | A | 8581 Flächen |
| Gebäude und Höhen | tiris Gebäude (Land Tirol, Höhe aus Laserscan) | A | 69247 Gebäude, Höhe bekannt bei 99% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | amtlich | A | 5635 Flächen |
| Einwohner, Beschäftigte | Statistik Austria | B | 14 von 14 Gemeinden |
| Bevölkerung 100-m-Raster | Statistik Austria (2026-01-01) | A | 180613 Einwohner im Raster, -0.02 % gegen die Gemeindezahlen |
| Alter × Geschlecht | Statistik Austria, Einzelaltersjahre je Gemeinde | A | 14 Gemeinden |
| Haushalte (AT) | Statistik Austria: Zahl je Gemeinde, Größen aus der Bundesland-Prognose auf die Gemeinde geneigt | B | Methode am Zensus 2022 (3 198 Gemeinden) geprüft: im Median 3,6 % der Haushalte in falscher Größenklasse, Großstädte 5–7 % |
| Wohnungen und Einwohner je Gebäude | Raster dasymetrisch nach Wohn-BGF verteilt (OSM-Typ, Adressen, Inselnutzung), Wohnungen aus Haushalten und Gebäude- und Wohnungszählung (Bezirk) | B/L | 104531 Wohnungen (Soll 104509) in 19426 Gebäuden; Kernstadt Gebäude mit 1/2/3+ Wohnungen 3221/1110/7204, Register 3053/1188/6456 |
| Synthetische Bevölkerung | iterative Haushaltsbildung nach Gargiulo et al. 2010 aus den Randverteilungen, Seed 1 | L | 178258 Personen, 86041 Haushalte, 6199 in Anstalten; Abweichung Alter×Geschlecht 0.00 %, Haushaltsgrößen 0.02 %, Personen je Gebäude 3.9 %, je 100-m-Zelle 0.2 % |
| Bekannte Schwäche | Haushaltstypen | – | Wohngemeinschaften sind in Universitätsstädten unterschätzt (P(Typ | Größe) bundesweit geschätzt; Berlin: 1,7 % statt 4,3 % der Haushalte); Anstaltsbewohner sind bis Phase G nach dem Restbedarf des Rasters auf Wohngebäude verteilt, nicht auf Heime |
| Betriebe | OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche (Betriebssynthese nach Le et al. 2016) | A/S | 15862 Betriebe (5317 aus OSM), 129212 Arbeitsplätze; Summe je Gemeinde amtlich (Beschäftigte am Arbeitsort); Branchenmix weicht 7.0 % vom Landesmix ab |
| Erwerbsstatus und Jobvergabe | Erwerbsquoten nach Alter × Geschlecht, auf die amtliche Zahl je Gemeinde skaliert; doppelt beschränktes Gravitationsmodell der Pendler (Furness) | B/L | 91317 Erwerbstätige (Abweichung 0.4 %), Arbeitsweg Median 2.7 km, 43605 Arbeitsplätze durch Einpendler von außerhalb; Auspendleranteil je Gemeinde ±0.44 Prozentpunkte zum amtlichen Wert |
| Verkehrsmittelwahl | verschachteltes Logit (Fahrzeug je Tour, Gehen/Öffis/Mitfahren je Weg) auf R5-Reisezeiten | S/L | Modal Split (Wege der Einwohner) oev 26 %, auto 26 %, rad 23 %, fuss 18 %, mitfahrer 8 %; Pkw je 1 000 Einwohner 366 (Annahme); Konstanten geschätzt, noch nicht an einem amtlichen Modal Split der Stadt geprüft |
| Verkehrssimulation (Kfz) | Warteschlangenmodell im Rust-Kern auf dem OSM-Netz, Routen im Gleichgewicht (MSA); Nachfrage aus den Tagesplänen, Regionalverkehr des Umlands, Wirtschaftsverkehr (Touren der Betriebe), Durchgangsverkehr aus Kordonzählstellen | L | Prüfung ohne Anpassung an 17 Zählstellen (Pkw, Median der Querschnitte entlang des Zählabschnitts): R² 0.749, Korrelation 0.887, mittlere Abweichung 20 %, Summe simuliert/gezählt 0.893; 354553 Fahrten, 3801012 Fz-km, mittlere Geschwindigkeit 35.7 km/h |
| Bekannte Schwäche | Verkehrsmenge | – | die simulierte Menge liegt unter den Zählungen, am stärksten auf den Hauptachsen; Raten des Wirtschafts- und Touristenverkehrs sind angenommen |
| Wirtschaftsverkehr (Pkw, Lieferwagen) | Tourenmodell nach WIVER, Fahrten je Arbeitsplatz nach Branche (Größenordnung KiD 2010) | S/L | 19382 Touren, 69157 Fahrten (0.535 je Arbeitsplatz); Raten je Branche angenommen, nicht an einer Erhebung der Stadt geprüft |
| Lkw-Lieferverkehr | Güterströme der Betriebe (Schritt wirtschaft) × Tonnen je Euro (Straßengüterverkehrsstatistik, Input-Output-Tabelle); Zuladung und Leerfahrten angenommen | B/L | 8.7 Mio. t im Jahr, 5289 Lkw-Fahrten je Werktag; Prüfung ohne Anpassung an 17 Zählstellen (Lkw): Korrelation 0.836, Summe simuliert/gezählt 0.292 |
| Bekannte Schwäche | Lkw-Menge | – | die Zählungen über 3,5 t enthalten auch Linien- und Reisebusse; ausländische Lkw fehlen in der Tonnenstatistik, Baustellen- und Entsorgungsverkehr sind über den Güterwert schlecht abgebildet |
| Wirtschaft: Umsätze und Bilanzen | Konsum der Haushalte und Gäste über die Besuche der Tagespläne (VGR-Konsum je Kopf), Bilanz je Betrieb nach Input-Output-Tabelle 2021 und VGR 2025, Lieferketten nach FLQ | B/L | Prüfung gegen die Gesamtrechnung (Produktionswert simuliert / Arbeitsplätze × Produktionswert je Arbeitsplatz) für die vom Konsum bestimmten Abteilungen: 45 0.31, 47 0.64, 55 0.27, 56 1.07; übrige Branchen per Konstruktion 1. 1216 von 15862 Betrieben mit Verlust |
| Gemeindefinanzen | Statistik Austria, Gemeindefinanzen (amtlich, 2019); Kommunalsteuer (3 % der Bruttolohnsumme) simuliert | A/L | simulierte Kommunalsteuer 126 Mio. € gegen amtliche Gemeindeabgaben insgesamt 119 Mio. € (2019, einschließlich Grundsteuer und sonstiger Abgaben; die Kommunalsteuer allein ist offen nicht ausgewiesen) |
| Touristenverkehr (Pkw) | Gäste und Ankünfte: Stadt Innsbruck, Beherbergungsstatistik 2025; Verhalten (Pkw-Anteil, Ausflüge, Tagesgäste) angenommen | A/S | 5397 Gäste je Nacht, 2934 Ankünfte je Tag, 3978 Pkw-Fahrten (Anreise 553, Ausflüge 604, Tagesgäste 832) |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | A | kalibriert an 39 Zählwerten, R² 0.782, mittlere Abweichung 40.9 % |
| Erreichbarkeit | R5 auf OSM-Netz + Fahrplan vvt.zip, bahn.zip | A | 410 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR, TRANSIT |
| Prüfung Öffi-Reisezeiten | eigene Auswertung von stop_times.txt gegen R5 | – | 20 von 20 innerhalb ±2 min |
