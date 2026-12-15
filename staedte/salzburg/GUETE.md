# Gütetabelle Salzburg

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | OSM | C | 9 Gemeinden, 27 Stadtteile |
| Landnutzung (Inseln) | OpenStreetMap: Baublöcke aus dem Straßennetz, Nutzung aus landuse/leisure/Gebäuden | C | Rückfall in Innsbruck gegen amtliche Daten geprüft: 76% der Fläche gleich; IoU wohnen 0.77, gewerbe 0.56, konsum 0.53, bildung 0.29, erholung 0.43, barriere 0.95 |
| Gebäude und Höhen | Overture Maps Buildings, Release 2026-11-18.0 | C | 82706 Gebäude, Höhe bekannt bei 55% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | – | – | keine; Konsum nur über die Geschäftsdichte erkannt |
| Einwohner, Beschäftigte | OSM population=*, Statistik Austria | B | 9 von 9 Gemeinden |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | C | nicht kalibriert: keine Zählstellen; Faktoren aus Innsbruck übertragen (nur Größenordnung) |
| Bekannte Schwäche | OSM-Rückfall | – | 15 Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang |
| Erreichbarkeit | R5 auf OSM-Netz | C | 753 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR; ohne Öffis (kein Fahrplan) |
