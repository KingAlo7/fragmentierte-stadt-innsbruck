//! stadtsim-wohnen: Wohnungsmarkt über mehrere Jahre (Umzüge, Leerstand, Marktmieten).
//!
//!     stadtsim-wohnen <wohnungen.parquet> <haushalte.parquet> <einstellungen.json> <umzuege.parquet> <wohnungen_aus.parquet>
//!
//! Eingaben (vom Schritt umzuege vorbereitet):
//!   wohnungen: id, x, y (Meter), zone, gemeinde, flaeche, haushalt (-1 = leer), sozial, miete_m2, marktmiete_m2, preis_m2, lage, mietdauer
//!   haushalte: id, personen, rate, arbeit_x, arbeit_y (NaN = ohne), einkommen, besitz (0 Miete, 1 Sozial, 2 Eigentum, 3 Sonstige)
//! Ausgaben: Umzüge (jahr, haushalt, neu, von, nach, personen, art) und der Zustand der Wohnungen am Ende; Jahresbilanz als JSON
//! auf stdout.

use anyhow::{Context, Result};
use arrow::array::{Array, ArrayRef, Float32Array, Int16Array, Int64Array, UInt16Array, UInt32Array, UInt8Array};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ArrowWriter;
use stadtsim_kern::wohnen::{simulieren, Besitz, Einstellungen, Haushalt, Wohnung};
use std::collections::HashMap;
use std::fs::File;
use std::sync::Arc;

fn spalte<'a, T: 'static>(b: &'a RecordBatch, n: &str) -> Result<&'a T> {
    b.column_by_name(n).with_context(|| format!("Spalte {n} fehlt"))?.as_any().downcast_ref::<T>().with_context(|| format!("Spalte {n}: anderer Typ"))
}

fn schreiben(datei: &str, felder: Vec<Field>, spalten: Vec<ArrayRef>) -> Result<()> {
    let batch = RecordBatch::try_new(Arc::new(Schema::new(felder)), spalten)?;
    let props = parquet::file::properties::WriterProperties::builder().set_compression(parquet::basic::Compression::SNAPPY).build();
    let mut w = ArrowWriter::try_new(File::create(datei)?, batch.schema(), Some(props))?;
    w.write(&batch)?;
    w.close()?;
    Ok(())
}

fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().collect();
    anyhow::ensure!(a.len() >= 6, "Aufruf: stadtsim-wohnen <wohnungen> <haushalte> <einstellungen.json> <umzuege.parquet> <wohnungen_aus.parquet>");
    let e: Einstellungen = serde_json::from_reader(File::open(&a[3])?)?;
    let mut haushalte = Vec::new();
    for b in ParquetRecordBatchReaderBuilder::try_new(File::open(&a[2])?)?.build()? {
        let b = b?;
        let (id, p, r) = (spalte::<Int64Array>(&b, "id")?, spalte::<UInt8Array>(&b, "personen")?, spalte::<Float32Array>(&b, "rate")?);
        let (ax, ay, ek) = (spalte::<Float32Array>(&b, "arbeit_x")?, spalte::<Float32Array>(&b, "arbeit_y")?, spalte::<Float32Array>(&b, "einkommen")?);
        let bs = spalte::<UInt8Array>(&b, "besitz")?;
        for i in 0..b.num_rows() {
            let arbeit = if ax.is_null(i) || ax.value(i).is_nan() { None } else { Some((ax.value(i), ay.value(i))) };
            haushalte.push(Haushalt { id: id.value(i), personen: p.value(i), rate: r.value(i), arbeit, einkommen: ek.value(i), besitz: Besitz::aus(bs.value(i)), wohnung: None });
        }
    }
    let index: HashMap<i64, u32> = haushalte.iter().enumerate().map(|(i, h)| (h.id, i as u32)).collect();
    let mut wohnungen = Vec::new();
    for b in ParquetRecordBatchReaderBuilder::try_new(File::open(&a[1])?)?.build()? {
        let b = b?;
        let (id, x, y) = (spalte::<Int64Array>(&b, "id")?, spalte::<Float32Array>(&b, "x")?, spalte::<Float32Array>(&b, "y")?);
        let (zone, gem, fl) = (spalte::<UInt32Array>(&b, "zone")?, spalte::<UInt16Array>(&b, "gemeinde")?, spalte::<Float32Array>(&b, "flaeche")?);
        let (hh, soz) = (spalte::<Int64Array>(&b, "haushalt")?, spalte::<UInt8Array>(&b, "sozial")?);
        let (mi, mm, pr) = (spalte::<Float32Array>(&b, "miete_m2")?, spalte::<Float32Array>(&b, "marktmiete_m2")?, spalte::<Float32Array>(&b, "preis_m2")?);
        let (lage, md) = (spalte::<Float32Array>(&b, "lage")?, spalte::<Float32Array>(&b, "mietdauer")?);
        for i in 0..b.num_rows() {
            let h = index.get(&hh.value(i)).copied();
            let wi = wohnungen.len() as u32;
            if let Some(hi) = h {
                haushalte[hi as usize].wohnung = Some(wi);
            }
            let m = if mi.is_null(i) || mi.value(i).is_nan() { mm.value(i) } else { mi.value(i) };
            wohnungen.push(Wohnung { id: id.value(i), x: x.value(i), y: y.value(i), zone: zone.value(i), gemeinde: gem.value(i), flaeche: fl.value(i),
                haushalt: h, sozial: soz.value(i) > 0, miete_m2: m, marktmiete_m2: mm.value(i), preis_m2: pr.value(i), lage: lage.value(i),
                mietdauer: if md.is_null(i) || md.value(i).is_nan() { 0.0 } else { md.value(i) } });
        }
    }
    let (umzuege, bilanz) = simulieren(&mut wohnungen, &mut haushalte, &e);
    schreiben(&a[4],
        vec![Field::new("jahr", DataType::Int16, false), Field::new("haushalt", DataType::Int64, false), Field::new("neu", DataType::Int64, false),
             Field::new("von", DataType::Int64, false), Field::new("nach", DataType::Int64, false), Field::new("personen", DataType::UInt8, false),
             Field::new("art", DataType::UInt8, false)],
        vec![Arc::new(Int16Array::from_iter_values(umzuege.iter().map(|u| u.jahr as i16))),
             Arc::new(Int64Array::from_iter_values(umzuege.iter().map(|u| u.haushalt))),
             Arc::new(Int64Array::from_iter_values(umzuege.iter().map(|u| u.neu))),
             Arc::new(Int64Array::from_iter_values(umzuege.iter().map(|u| u.von))),
             Arc::new(Int64Array::from_iter_values(umzuege.iter().map(|u| u.nach))),
             Arc::new(UInt8Array::from_iter_values(umzuege.iter().map(|u| u.personen))),
             Arc::new(UInt8Array::from_iter_values(umzuege.iter().map(|u| u.art)))])?;
    schreiben(&a[5],
        vec![Field::new("id", DataType::Int64, false), Field::new("haushalt", DataType::Int64, false), Field::new("besitz", DataType::UInt8, false),
             Field::new("miete_m2", DataType::Float32, false), Field::new("marktmiete_m2", DataType::Float32, false),
             Field::new("preis_m2", DataType::Float32, false), Field::new("mietdauer", DataType::Float32, false)],
        vec![Arc::new(Int64Array::from_iter_values(wohnungen.iter().map(|w| w.id))),
             Arc::new(Int64Array::from_iter_values(wohnungen.iter().map(|w| w.haushalt.map(|h| haushalte[h as usize].id).unwrap_or(-1)))),
             Arc::new(UInt8Array::from_iter_values(wohnungen.iter().map(|w| w.haushalt.map(|h| haushalte[h as usize].besitz.code()).unwrap_or(255)))),
             Arc::new(Float32Array::from_iter_values(wohnungen.iter().map(|w| w.miete_m2))),
             Arc::new(Float32Array::from_iter_values(wohnungen.iter().map(|w| w.marktmiete_m2))),
             Arc::new(Float32Array::from_iter_values(wohnungen.iter().map(|w| w.preis_m2))),
             Arc::new(Float32Array::from_iter_values(wohnungen.iter().map(|w| w.mietdauer)))])?;
    println!("{}", serde_json::json!({"jahre": bilanz, "haushalte": haushalte.len(), "wohnungen": wohnungen.len()}));
    Ok(())
}
