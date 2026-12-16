//! Tagesabläufe der Personen für den Inspektor: Aktivitäten (`plaene.parquet`), Wege mit Verkehrsmittel (`wege.parquet`)
//! und, für Autofahrten, die simulierte Route (`kfz_routen.parquet` mit `strassen_links.parquet`) aus `staedte/<stadt>/daten/`.

use crate::modell::{lesen, spalte, text};
use anyhow::Result;
use arrow::array::{Array, Float64Array, Int16Array, Int32Array, Int64Array, Int8Array, ListArray, UInt32Array};
use serde::Serialize;
use std::collections::HashMap;
use std::path::Path;

#[derive(Clone, Debug, Serialize)]
pub struct Aktivitaet {
    pub nr: i8,
    /// H Wohnung, A Arbeit, B Bildung, E Einkauf, R Erledigung, F Freizeit, V Besuch, außen = ausserhalb des Gebiets
    pub aktivitaet: String,
    pub ort: String,
    pub lon: Option<f64>,
    pub lat: Option<f64>,
    pub beginn_min: i16,
    /// -1 = bis zum Ende des Tages
    pub ende_min: i16,
}

#[derive(Clone, Debug, Serialize)]
pub struct Weg {
    pub nr: i8,
    pub zweck: String,
    pub abfahrt_min: i16,
    pub dauer_min: i16,
    pub modus: String,
    pub luftlinie_km: f64,
    pub von: Option<[f64; 2]>,
    pub nach: Option<[f64; 2]>,
    /// Autofahrten: Linie der simulierten Route (lon, lat)
    pub route: Option<Vec<[f64; 2]>>,
}

#[derive(Default)]
pub struct Tagesablaeufe {
    plaene: HashMap<i64, Vec<Aktivitaet>>,
    wege: HashMap<i64, Vec<Weg>>,
    /// je Person die Autofahrten: (Abfahrt in s, Strecken)
    routen: HashMap<i64, Vec<(i32, Vec<u32>)>>,
    strecken: Vec<Vec<[f64; 2]>>,
}

fn opt(a: &Float64Array, i: usize) -> Option<f64> {
    (!a.is_null(i) && a.value(i).is_finite()).then(|| a.value(i))
}

impl Tagesablaeufe {
    pub fn laden(daten: impl AsRef<Path>) -> Result<Tagesablaeufe> {
        let d = daten.as_ref();
        let mut t = Tagesablaeufe::default();
        for b in lesen(&d.join("plaene.parquet"), &["person", "nr", "aktivitaet", "ort", "lon", "lat", "beginn_min", "ende_min"])? {
            let b = b?;
            let (p, nr) = (spalte::<Int64Array>(&b, "person")?, spalte::<Int8Array>(&b, "nr")?);
            let (lon, lat) = (spalte::<Float64Array>(&b, "lon")?, spalte::<Float64Array>(&b, "lat")?);
            let (bg, en) = (spalte::<Int16Array>(&b, "beginn_min")?, spalte::<Int16Array>(&b, "ende_min")?);
            for i in 0..b.num_rows() {
                t.plaene.entry(p.value(i)).or_default().push(Aktivitaet {
                    nr: nr.value(i), aktivitaet: text(&b, "aktivitaet", i)?, ort: text(&b, "ort", i)?,
                    lon: opt(lon, i), lat: opt(lat, i), beginn_min: bg.value(i), ende_min: en.value(i),
                });
            }
        }
        let felder = ["person", "nr", "zweck", "abfahrt_min", "dauer_min", "modus", "luftlinie_km", "von_lon", "von_lat", "nach_lon", "nach_lat"];
        for b in lesen(&d.join("wege.parquet"), &felder)? {
            let b = b?;
            let (p, nr) = (spalte::<Int64Array>(&b, "person")?, spalte::<Int8Array>(&b, "nr")?);
            let (ab, da) = (spalte::<Int16Array>(&b, "abfahrt_min")?, spalte::<Int16Array>(&b, "dauer_min")?);
            let km = spalte::<Float64Array>(&b, "luftlinie_km")?;
            let k: Vec<&Float64Array> = ["von_lon", "von_lat", "nach_lon", "nach_lat"].iter().map(|n| spalte::<Float64Array>(&b, n)).collect::<Result<_>>()?;
            for i in 0..b.num_rows() {
                let punkt = |x: &Float64Array, y: &Float64Array| Some([opt(x, i)?, opt(y, i)?]);
                t.wege.entry(p.value(i)).or_default().push(Weg {
                    nr: nr.value(i), zweck: text(&b, "zweck", i)?, abfahrt_min: ab.value(i), dauer_min: da.value(i), modus: text(&b, "modus", i)?,
                    luftlinie_km: km.value(i), von: punkt(k[0], k[1]), nach: punkt(k[2], k[3]), route: None,
                });
            }
        }
        // Routen der Autofahrten (nur wenn die Verkehrssimulation gelaufen ist)
        if d.join("kfz_routen.parquet").exists() && d.join("strassen_links.parquet").exists() {
            for b in lesen(&d.join("strassen_links.parquet"), &["lon", "lat"])? {
                let b = b?;
                let (lo, la) = (spalte::<ListArray>(&b, "lon")?, spalte::<ListArray>(&b, "lat")?);
                for i in 0..b.num_rows() {
                    let (x, y) = (lo.value(i), la.value(i));
                    let (x, y) = (x.as_any().downcast_ref::<Float64Array>().unwrap(), y.as_any().downcast_ref::<Float64Array>().unwrap());
                    t.strecken.push((0..x.len()).map(|j| [x.value(j), y.value(j)]).collect());
                }
            }
            for b in lesen(&d.join("kfz_routen.parquet"), &["person", "abfahrt_s", "strecken"])? {
                let b = b?;
                let (p, ab, st) = (spalte::<Int64Array>(&b, "person")?, spalte::<Int32Array>(&b, "abfahrt_s")?, spalte::<ListArray>(&b, "strecken")?);
                for i in 0..b.num_rows() {
                    if p.value(i) < 0 {
                        continue;   // Umland, Wirtschaft, Touristen, Durchgang: keine Person des Gebiets
                    }
                    let v = st.value(i);
                    let v = v.as_any().downcast_ref::<UInt32Array>().unwrap();
                    t.routen.entry(p.value(i)).or_default().push((ab.value(i), v.values().to_vec()));
                }
            }
        }
        Ok(t)
    }

    pub fn personen(&self) -> usize {
        self.plaene.len()
    }

    /// Tagesablauf einer Person: Aktivitäten und Wege; Autofahrten (als Lenker) mit simulierter Route.
    pub fn person(&self, id: i64) -> Option<(Vec<Aktivitaet>, Vec<Weg>)> {
        let plan = self.plaene.get(&id)?.clone();
        let mut wege = self.wege.get(&id).cloned().unwrap_or_default();
        if let Some(r) = self.routen.get(&id) {
            for w in wege.iter_mut().filter(|w| w.modus == "auto") {
                // die Fahrt mit derselben Abfahrtsminute (kfz_nachfrage: Abfahrt = Minute · 60 + Zufall 0–59)
                if let Some((_, s)) = r.iter().find(|(a, _)| a / 60 == w.abfahrt_min.max(0) as i32) {
                    let mut linie: Vec<[f64; 2]> = Vec::new();
                    for &l in s {
                        if let Some(g) = self.strecken.get(l as usize) {
                            linie.extend(g.iter().skip(if linie.is_empty() { 0 } else { 1 }));
                        }
                    }
                    w.route = Some(linie);
                }
            }
        }
        Some((plan, wege))
    }
}
