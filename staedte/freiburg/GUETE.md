# Gütetabelle Freiburg

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | OSM | C | 20 Gemeinden, 20 Stadtteile |
| Landnutzung (Inseln) | OpenStreetMap: Baublöcke aus dem Straßennetz, Nutzung aus landuse/leisure/Gebäuden | C | Rückfall in Innsbruck gegen amtliche Daten geprüft: 76% der Fläche gleich; IoU wohnen 0.77, gewerbe 0.56, konsum 0.53, bildung 0.29, erholung 0.43, barriere 0.95 |
| Gebäude und Höhen | Overture Maps Buildings, Release 2026-11-18.0 | C | 208805 Gebäude, Höhe bekannt bei 20% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | – | – | keine; Konsum nur über die Geschäftsdichte erkannt |
| Einwohner, Beschäftigte | OSM population=* | C | 5 von 20 Gemeinden (ohne Breisach am Rhein, Merdingen, Glottertal, Münstertal/Schwarzwald, Oberried, Schallstadt, Bollschweil, Ebringen, Au, Merzhausen, Horben, Gottenheim, Bad Krozingen, Gundelfingen, Vörstetten) |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | C | nicht kalibriert: keine Zählstellen; Faktoren aus Innsbruck übertragen (nur Größenordnung) |
| Bekannte Schwäche | OSM-Rückfall | – | 5 Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang |
| Erreichbarkeit | R5 auf OSM-Netz | C | 828 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR; ohne Öffis (kein Fahrplan) |
