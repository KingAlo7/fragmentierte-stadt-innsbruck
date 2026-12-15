# Gütetabelle Innsbruck

Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).

| Ebene | Quelle | Stufe | Güte |
|---|---|---|---|
| Grenzen | Datei im Repo (amtlich/OSM, von Hand geprüft) | A | 14 Gemeinden, 9 Stadtteile |
| Landnutzung (Inseln) | tiris Realnutzungskartierung (Land Tirol, amtlich, M 1:1000) | A | 8581 Flächen |
| Gebäude und Höhen | tiris Gebäude (Land Tirol, Höhe aus Laserscan) | A | 69247 Gebäude, Höhe bekannt bei 99% (Rest aus der Grundfläche geschätzt) |
| Flächenwidmung | amtlich | A | 5635 Flächen |
| Einwohner, Beschäftigte | Statistik Austria | B | 14 von 14 Gemeinden |
| Verkehrsmodell (Kfz) | Gravitationsmodell auf dem OSM-Netz | A | kalibriert an 39 Zählwerten, R² 0.782, mittlere Abweichung 40.9 % |
| Erreichbarkeit | R5 auf OSM-Netz + Fahrplan vvt.zip, bahn.zip | A | 410 Wohnlagen; Verkehrsmittel WALK, BICYCLE, CAR, TRANSIT |
| Prüfung Öffi-Reisezeiten | eigene Auswertung von stop_times.txt gegen R5 | – | 20 von 20 innerhalb ±2 min |
