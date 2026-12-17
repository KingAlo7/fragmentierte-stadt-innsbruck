//! Stadtmodell laden: `modell.json`, `gebaeude.parquet`, `haushalte.parquet`, `personen.parquet` und `betriebe.parquet`
//! aus `staedte/<stadt>/modell/`.

use anyhow::{bail, Context, Result};
use arrow::array::{Array, Float64Array, Int16Array, Int32Array, Int64Array, Int8Array, LargeStringArray, StringArray};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ProjectionMask;
use serde::{Deserialize, Serialize};
use std::fs::File;
use std::path::{Path, PathBuf};

/// Version des Stadtmodells, die dieser Kern versteht.
pub const SCHEMA: u32 = 3;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Ebene {
    pub id: String,
    pub datei: String,
    pub art: String,
    #[serde(default)]
    pub titel: String,
    #[serde(default)]
    pub quelle: String,
    #[serde(default)]
    pub stufe: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ModellMeta {
    pub schema: u32,
    pub id: String,
    pub name: String,
    #[serde(default)]
    pub kernstadt: String,
    /// West, Süd, Ost, Nord (WGS 84)
    pub bbox: [f64; 4],
    pub mitte: [f64; 2],
    #[serde(default)]
    pub epsg: Option<u32>,
    pub ebenen: Vec<Ebene>,
    #[serde(default)]
    pub kennzahlen: serde_json::Value,
}

/// Ein Gebäude im Startzustand.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Gebaeude {
    pub id: i64,
    pub lon: f64,
    pub lat: f64,
    pub flaeche_m2: f64,
    pub geschosse: i16,
    pub bgf_m2: f64,
    /// Kategorie der Insel, in der das Gebäude liegt (wohnen, konsum, gewerbe …); ab Phase B/C aus den Agenten
    pub nutzung: String,
    /// Bauform des Wohnens (gehoben, gemischt, gross), sonst leer
    pub bauform: String,
    /// Wohnungen im Gebäude (Schritt wohnungen)
    pub wohnungen: i32,
    /// Einwohner laut dasymetrischer Verteilung des Rasters (Soll für die Synthese)
    pub einwohner: i32,
}

/// Haushaltstyp (Zensus-Einteilung nach Kernfamilie).
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "snake_case")]
pub enum HaushaltsTyp {
    Allein,
    Paar,
    PaarKinder,
    Alleinerziehend,
    Mehrpersonen,
    /// Bewohner von Heimen und Studentenheimen (je Person ein Eintrag)
    Anstalt,
}

impl HaushaltsTyp {
    fn aus(s: &str) -> Result<Self> {
        Ok(match s {
            "allein" => Self::Allein,
            "paar" => Self::Paar,
            "paar_kinder" => Self::PaarKinder,
            "alleinerziehend" => Self::Alleinerziehend,
            "mehrpersonen" => Self::Mehrpersonen,
            "anstalt" => Self::Anstalt,
            x => bail!("unbekannter Haushaltstyp {x}"),
        })
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Haushalt {
    pub id: i64,
    /// Gebäude-ID oder -1 (ohne Wohnung im Gebiet)
    pub gebaeude: i64,
    pub typ: HaushaltsTyp,
    pub groesse: i16,
}

/// Rolle einer Person im Haushalt.
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "snake_case")]
pub enum Rolle {
    Elternteil,
    Kind,
    Partner,
    Angehoerig,
    Mitglied,
    Allein,
    Anstalt,
}

impl Rolle {
    fn aus(s: &str) -> Result<Self> {
        Ok(match s {
            "elternteil" => Self::Elternteil,
            "kind" => Self::Kind,
            "partner" => Self::Partner,
            "angehoerig" => Self::Angehoerig,
            "mitglied" => Self::Mitglied,
            "allein" => Self::Allein,
            "anstalt" => Self::Anstalt,
            x => bail!("unbekannte Rolle {x}"),
        })
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Person {
    pub id: i64,
    pub haushalt: i64,
    pub gebaeude: i64,
    /// Alter in Jahren (100 = 100 und älter)
    pub alter: u8,
    /// 1 = männlich, 2 = weiblich
    pub geschlecht: u8,
    pub rolle: Rolle,
    /// Erwerbsstatus (erwerbstaetig, arbeitslos, schueler, student, pension, haushalt, kindergarten, kleinkind)
    pub status: String,
    /// Arbeitsplatz: Betriebs-ID oder -1 (keiner oder außerhalb des Gebiets)
    pub betrieb: i64,
}

/// Ein Betrieb (Arbeitsstätte) im Startzustand.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Betrieb {
    pub id: i64,
    /// Gebäude-ID oder -1
    pub gebaeude: i64,
    pub lon: f64,
    pub lat: f64,
    pub gemeinde: String,
    /// ÖNACE/WZ-Abschnitt (A*10): A, B-E, F, G-I, J, K, L, M-N, O-Q, R-U
    pub branche: String,
    pub typ: String,
    pub name: String,
    pub arbeitsplaetze: i32,
    /// davon mit Personen aus dem Gebiet besetzt
    pub besetzt: i32,
    /// davon mit Einpendlern von außerhalb
    pub einpendler: i32,
    /// osm oder synthetisch
    pub quelle: String,
    pub oeffnungszeiten: String,
}

pub struct Modell {
    pub ordner: PathBuf,
    pub meta: ModellMeta,
    pub gebaeude: Vec<Gebaeude>,
    pub haushalte: Vec<Haushalt>,
    pub personen: Vec<Person>,
    pub betriebe: Vec<Betrieb>,
    /// Wohnungen mit Rechtsverhältnis, Miete und Preis (Phase F; leer, wenn das Modell keine wohnungen.parquet hat)
    pub wohnungen: Vec<Wohnung>,
}

/// Eine Wohnung (Schritt wohnungsmarkt).
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Wohnung {
    pub id: i64,
    pub gebaeude: i64,
    pub flaeche_m2: f64,
    /// Haushalt (-1 = leer)
    pub haushalt: i64,
    /// hauseigentum, wohnungseigentum, gemeinde, genossenschaft, miete, sonstige oder leer
    pub rechtsverhaeltnis: String,
    pub mietdauer: Option<f64>,
    /// bezahlte Nettomiete je m² (nur Mieter)
    pub miete_m2: Option<f64>,
    pub marktmiete_m2: f64,
    pub preis_m2: f64,
}

impl Modell {
    pub fn laden(ordner: impl AsRef<Path>) -> Result<Modell> {
        let ordner = ordner.as_ref().to_path_buf();
        let meta: ModellMeta = serde_json::from_reader(
            File::open(ordner.join("modell.json")).with_context(|| format!("{} fehlt", ordner.join("modell.json").display()))?,
        )
        .context("modell.json lesen")?;
        if meta.schema != SCHEMA {
            bail!("Stadtmodell hat Schema {}, der Kern versteht {}", meta.schema, SCHEMA);
        }
        let gebaeude = gebaeude_laden(&ordner.join("gebaeude.parquet"))?;
        let haushalte = haushalte_laden(&ordner.join("haushalte.parquet"))?;
        let personen = personen_laden(&ordner.join("personen.parquet"))?;
        let betriebe = betriebe_laden(&ordner.join("betriebe.parquet"))?;
        let w = ordner.join("wohnungen.parquet");
        let wohnungen = if w.exists() { wohnungen_laden(&w)? } else { Vec::new() };
        Ok(Modell { ordner, meta, gebaeude, haushalte, personen, betriebe, wohnungen })
    }
}

pub(crate) fn spalte<'a, T: 'static>(batch: &'a arrow::record_batch::RecordBatch, name: &str) -> Result<&'a T> {
    batch
        .column_by_name(name)
        .with_context(|| format!("Spalte {name} fehlt"))?
        .as_any()
        .downcast_ref::<T>()
        .with_context(|| format!("Spalte {name} hat einen anderen Typ"))
}

pub(crate) fn text(batch: &arrow::record_batch::RecordBatch, name: &str, i: usize) -> Result<String> {
    let c = batch.column_by_name(name).with_context(|| format!("Spalte {name} fehlt"))?;
    if let Some(a) = c.as_any().downcast_ref::<LargeStringArray>() {
        return Ok(if a.is_null(i) { String::new() } else { a.value(i).to_string() });
    }
    if let Some(a) = c.as_any().downcast_ref::<StringArray>() {
        return Ok(if a.is_null(i) { String::new() } else { a.value(i).to_string() });
    }
    bail!("Spalte {name} ist kein Text")
}

/// Parquet-Datei mit den genannten Spalten lesen (andere Spalten, etwa die Geometrie, werden übersprungen).
pub(crate) fn lesen(pfad: &Path, felder: &[&str]) -> Result<parquet::arrow::arrow_reader::ParquetRecordBatchReader> {
    let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(pfad).with_context(|| format!("{} fehlt", pfad.display()))?)?;
    let schema = builder.metadata().file_metadata().schema_descr_ptr();
    // Blätter je Feld (bei Listen heißt das Blatt etwa lon.list.element: verglichen wird der erste Teil des Pfads)
    let mut idx: Vec<usize> = Vec::new();
    for f in felder {
        let n0 = idx.len();
        idx.extend((0..schema.num_columns()).filter(|&i| schema.column(i).path().parts().first().map(|x| x.as_str()) == Some(*f)));
        if idx.len() == n0 {
            bail!("{}: Spalte {f} fehlt", pfad.display());
        }
    }
    Ok(builder.with_projection(ProjectionMask::leaves(&schema, idx)).build()?)
}

fn haushalte_laden(pfad: &Path) -> Result<Vec<Haushalt>> {
    let mut out = Vec::new();
    for batch in lesen(pfad, &["id", "gebaeude", "typ", "groesse"])? {
        let b = batch?;
        let id = spalte::<Int64Array>(&b, "id")?;
        let geb = spalte::<Int64Array>(&b, "gebaeude")?;
        let gr = spalte::<Int16Array>(&b, "groesse")?;
        for i in 0..b.num_rows() {
            out.push(Haushalt { id: id.value(i), gebaeude: geb.value(i), typ: HaushaltsTyp::aus(&text(&b, "typ", i)?)?, groesse: gr.value(i) });
        }
    }
    Ok(out)
}

fn personen_laden(pfad: &Path) -> Result<Vec<Person>> {
    let mut out = Vec::new();
    for batch in lesen(pfad, &["id", "haushalt", "gebaeude", "alter", "geschlecht", "rolle", "status", "betrieb"])? {
        let b = batch?;
        let id = spalte::<Int64Array>(&b, "id")?;
        let hh = spalte::<Int64Array>(&b, "haushalt")?;
        let geb = spalte::<Int64Array>(&b, "gebaeude")?;
        let alter = spalte::<Int8Array>(&b, "alter")?;
        let gs = spalte::<Int8Array>(&b, "geschlecht")?;
        let bt = spalte::<Int64Array>(&b, "betrieb")?;
        for i in 0..b.num_rows() {
            out.push(Person {
                id: id.value(i),
                haushalt: hh.value(i),
                gebaeude: geb.value(i),
                alter: alter.value(i) as u8,
                geschlecht: gs.value(i) as u8,
                rolle: Rolle::aus(&text(&b, "rolle", i)?)?,
                status: text(&b, "status", i)?,
                betrieb: bt.value(i),
            });
        }
    }
    Ok(out)
}

fn betriebe_laden(pfad: &Path) -> Result<Vec<Betrieb>> {
    let felder = ["id", "gebaeude", "lon", "lat", "gemeinde", "branche", "typ", "name", "arbeitsplaetze", "besetzt", "einpendler", "quelle", "oeffnungszeiten"];
    let mut out = Vec::new();
    for batch in lesen(pfad, &felder)? {
        let b = batch?;
        let id = spalte::<Int64Array>(&b, "id")?;
        let geb = spalte::<Int64Array>(&b, "gebaeude")?;
        let lon = spalte::<Float64Array>(&b, "lon")?;
        let lat = spalte::<Float64Array>(&b, "lat")?;
        let ap = spalte::<Int32Array>(&b, "arbeitsplaetze")?;
        let bs = spalte::<Int32Array>(&b, "besetzt")?;
        let ep = spalte::<Int32Array>(&b, "einpendler")?;
        for i in 0..b.num_rows() {
            out.push(Betrieb {
                id: id.value(i),
                gebaeude: geb.value(i),
                lon: lon.value(i),
                lat: lat.value(i),
                gemeinde: text(&b, "gemeinde", i)?,
                branche: text(&b, "branche", i)?,
                typ: text(&b, "typ", i)?,
                name: text(&b, "name", i)?,
                arbeitsplaetze: ap.value(i),
                besetzt: bs.value(i),
                einpendler: ep.value(i),
                quelle: text(&b, "quelle", i)?,
                oeffnungszeiten: text(&b, "oeffnungszeiten", i)?,
            });
        }
    }
    Ok(out)
}

fn wohnungen_laden(pfad: &Path) -> Result<Vec<Wohnung>> {
    let felder = ["id", "gebaeude", "flaeche_m2", "haushalt", "rechtsverhaeltnis", "mietdauer", "miete_m2", "marktmiete_m2", "preis_m2"];
    let wert = |a: &Float64Array, i: usize| if a.is_null(i) || a.value(i).is_nan() { None } else { Some(a.value(i)) };
    let mut out = Vec::new();
    for batch in lesen(pfad, &felder)? {
        let b = batch?;
        let (id, geb, hh) = (spalte::<Int64Array>(&b, "id")?, spalte::<Int64Array>(&b, "gebaeude")?, spalte::<Int64Array>(&b, "haushalt")?);
        let (fl, md, mi) = (spalte::<Float64Array>(&b, "flaeche_m2")?, spalte::<Float64Array>(&b, "mietdauer")?, spalte::<Float64Array>(&b, "miete_m2")?);
        let (mm, pr) = (spalte::<Float64Array>(&b, "marktmiete_m2")?, spalte::<Float64Array>(&b, "preis_m2")?);
        for i in 0..b.num_rows() {
            out.push(Wohnung { id: id.value(i), gebaeude: geb.value(i), flaeche_m2: fl.value(i), haushalt: hh.value(i),
                rechtsverhaeltnis: text(&b, "rechtsverhaeltnis", i)?, mietdauer: wert(md, i), miete_m2: wert(mi, i),
                marktmiete_m2: wert(mm, i).unwrap_or(0.0), preis_m2: wert(pr, i).unwrap_or(0.0) });
        }
    }
    Ok(out)
}

fn gebaeude_laden(pfad: &Path) -> Result<Vec<Gebaeude>> {
    let reader = lesen(pfad, &["id", "lon", "lat", "flaeche_m2", "geschosse", "bgf_m2", "nutzung", "bauform", "wohnungen", "einwohner"])?;
    let mut out = Vec::new();
    for batch in reader {
        let b = batch?;
        let id = spalte::<Int64Array>(&b, "id")?;
        let lon = spalte::<Float64Array>(&b, "lon")?;
        let lat = spalte::<Float64Array>(&b, "lat")?;
        let fl = spalte::<Float64Array>(&b, "flaeche_m2")?;
        let gs = spalte::<Int16Array>(&b, "geschosse")?;
        let bgf = spalte::<Float64Array>(&b, "bgf_m2")?;
        let whg = spalte::<Int32Array>(&b, "wohnungen")?;
        let ew = spalte::<Int32Array>(&b, "einwohner")?;
        for i in 0..b.num_rows() {
            out.push(Gebaeude {
                id: id.value(i),
                lon: lon.value(i),
                lat: lat.value(i),
                flaeche_m2: fl.value(i),
                geschosse: gs.value(i),
                bgf_m2: bgf.value(i),
                nutzung: text(&b, "nutzung", i)?,
                bauform: text(&b, "bauform", i)?,
                wohnungen: whg.value(i),
                einwohner: ew.value(i),
            });
        }
    }
    Ok(out)
}
