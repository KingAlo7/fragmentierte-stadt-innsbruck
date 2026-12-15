//! Stadtmodell laden: `modell.json` und `gebaeude.parquet` aus `staedte/<stadt>/modell/`.

use anyhow::{bail, Context, Result};
use arrow::array::{Array, Float64Array, Int16Array, Int64Array, LargeStringArray, StringArray};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ProjectionMask;
use serde::{Deserialize, Serialize};
use std::fs::File;
use std::path::{Path, PathBuf};

/// Version des Stadtmodells, die dieser Kern versteht.
pub const SCHEMA: u32 = 1;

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
}

pub struct Modell {
    pub ordner: PathBuf,
    pub meta: ModellMeta,
    pub gebaeude: Vec<Gebaeude>,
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
        Ok(Modell { ordner, meta, gebaeude })
    }
}

fn spalte<'a, T: 'static>(batch: &'a arrow::record_batch::RecordBatch, name: &str) -> Result<&'a T> {
    batch
        .column_by_name(name)
        .with_context(|| format!("Spalte {name} fehlt"))?
        .as_any()
        .downcast_ref::<T>()
        .with_context(|| format!("Spalte {name} hat einen anderen Typ"))
}

fn text(batch: &arrow::record_batch::RecordBatch, name: &str, i: usize) -> Result<String> {
    let c = batch.column_by_name(name).with_context(|| format!("Spalte {name} fehlt"))?;
    if let Some(a) = c.as_any().downcast_ref::<LargeStringArray>() {
        return Ok(if a.is_null(i) { String::new() } else { a.value(i).to_string() });
    }
    if let Some(a) = c.as_any().downcast_ref::<StringArray>() {
        return Ok(if a.is_null(i) { String::new() } else { a.value(i).to_string() });
    }
    bail!("Spalte {name} ist kein Text")
}

fn gebaeude_laden(pfad: &Path) -> Result<Vec<Gebaeude>> {
    let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(pfad).with_context(|| format!("{} fehlt", pfad.display()))?)?;
    let schema = builder.metadata().file_metadata().schema_descr_ptr();
    let felder = ["id", "lon", "lat", "flaeche_m2", "geschosse", "bgf_m2", "nutzung", "bauform"];
    let idx: Vec<usize> = felder
        .iter()
        .map(|f| (0..schema.num_columns()).find(|&i| schema.column(i).name() == *f).with_context(|| format!("Spalte {f} fehlt")))
        .collect::<Result<_>>()?;
    let reader = builder.with_projection(ProjectionMask::leaves(&schema, idx)).build()?;
    let mut out = Vec::new();
    for batch in reader {
        let b = batch?;
        let id = spalte::<Int64Array>(&b, "id")?;
        let lon = spalte::<Float64Array>(&b, "lon")?;
        let lat = spalte::<Float64Array>(&b, "lat")?;
        let fl = spalte::<Float64Array>(&b, "flaeche_m2")?;
        let gs = spalte::<Int16Array>(&b, "geschosse")?;
        let bgf = spalte::<Float64Array>(&b, "bgf_m2")?;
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
            });
        }
    }
    Ok(out)
}
