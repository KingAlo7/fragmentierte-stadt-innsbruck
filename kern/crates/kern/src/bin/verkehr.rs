//! stadtsim-verkehr: Verkehrssimulation eines Stadtgebiets.
//!
//!     stadtsim-verkehr <strassen_links.parquet> <kfz_fahrten.parquet> <ausgabe.parquet> [--durchlaeufe 5] [--neuwahl 0.3] [--seed 1]
//!                      [--routen routen.parquet]
//!
//! Schreibt je Strecke die Einfahrten (b0..b23, davon Lkw l0..l23) und die mittlere Fahrzeit je Stunde (t0..t23) und gibt eine
//! Zusammenfassung als JSON auf stdout aus. Mit --routen zusätzlich je Fahrt die Strecken der Route (Spalten id, strecken).

use anyhow::{Context, Result};
use arrow::array::{Array, ArrayRef, ListBuilder, UInt32Builder, UInt8Array, Float32Array, Int16Array, Int32Array, Int64Array, UInt32Array};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ArrowWriter;
use stadtsim_kern::verkehr::{Einstellungen, Fahrt, Netz, Strecke, STUNDEN};
use std::fs::File;
use std::sync::Arc;
use std::time::Instant;

fn spalte<'a, T: 'static>(b: &'a RecordBatch, n: &str) -> Result<&'a T> {
    b.column_by_name(n).with_context(|| format!("Spalte {n} fehlt"))?.as_any().downcast_ref::<T>().with_context(|| format!("Spalte {n}: anderer Typ"))
}

fn arg(name: &str) -> Option<String> {
    let a: Vec<String> = std::env::args().collect();
    a.iter().position(|x| x == name).and_then(|i| a.get(i + 1).cloned())
}

fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().collect();
    anyhow::ensure!(a.len() >= 4, "Aufruf: stadtsim-verkehr <links.parquet> <fahrten.parquet> <ausgabe.parquet> [--durchlaeufe n] [--neuwahl x] [--seed s]");
    let t0 = Instant::now();
    let mut strecken = Vec::new();
    for b in ParquetRecordBatchReaderBuilder::try_new(File::open(&a[1])?)?.build()? {
        let b = b?;
        let (von, nach) = (spalte::<Int64Array>(&b, "von")?, spalte::<Int64Array>(&b, "nach")?);
        let (l, v, k) = (spalte::<Float32Array>(&b, "laenge_m")?, spalte::<Float32Array>(&b, "v_kmh")?, spalte::<Float32Array>(&b, "kap_h")?);
        let st = spalte::<Int16Array>(&b, "streifen")?;
        for i in 0..b.num_rows() {
            strecken.push(Strecke { von: von.value(i) as u32, nach: nach.value(i) as u32, laenge_m: l.value(i), v_kmh: v.value(i), kap_h: k.value(i), streifen: st.value(i) as u16 });
        }
    }
    let mut fahrten = Vec::new();
    for b in ParquetRecordBatchReaderBuilder::try_new(File::open(&a[2])?)?.build()? {
        let b = b?;
        let (id, von, nach) = (spalte::<Int64Array>(&b, "id")?, spalte::<Int64Array>(&b, "von")?, spalte::<Int64Array>(&b, "nach")?);
        let ab = spalte::<Int32Array>(&b, "abfahrt_s")?;
        // optional: lkw (UInt8, 1 = Lkw mit 2 Pkw-Einheiten)
        let lkw = b.column_by_name("lkw").and_then(|c| c.as_any().downcast_ref::<UInt8Array>().cloned());
        for i in 0..b.num_rows() {
            let ist_lkw = lkw.as_ref().map(|a| !a.is_null(i) && a.value(i) > 0).unwrap_or(false);
            fahrten.push(Fahrt { id: id.value(i), von: von.value(i) as u32, nach: nach.value(i) as u32, abfahrt_s: ab.value(i).max(0) as u32,
                                 pe: if ist_lkw { 2.0 } else { 1.0 }, lkw: ist_lkw });
        }
    }
    let e = Einstellungen {
        durchlaeufe: arg("--durchlaeufe").and_then(|x| x.parse().ok()).unwrap_or(5),
        neuwahl_anteil: arg("--neuwahl").and_then(|x| x.parse().ok()).unwrap_or(0.3),
        seed: arg("--seed").and_then(|x| x.parse().ok()).unwrap_or(1),
        ..Default::default()
    };
    let netz = Netz::neu(strecken);
    eprintln!("Netz {} Knoten, {} Strecken; {} Fahrten; geladen in {:.1}s", netz.knoten, netz.strecken.len(), fahrten.len(), t0.elapsed().as_secs_f32());
    let mut durchlaeufe = Vec::new();
    let (erg, routen) = netz.gleichgewicht(&fahrten, &e, |k, r| {
        eprintln!(
            "Durchlauf {k}: angekommen {}, nicht angekommen {}, durchgelassen {}, {:.0} Fz-km, mittlere Geschwindigkeit {:.1} km/h ({:.0}s)",
            r.angekommen, r.nicht_angekommen, r.durchgelassen, r.fahrzeug_km, r.fahrzeug_km / r.fahrzeug_h.max(1e-9), t0.elapsed().as_secs_f32()
        );
        durchlaeufe.push(serde_json::json!({"durchlauf": k, "angekommen": r.angekommen, "nicht_angekommen": r.nicht_angekommen,
            "durchgelassen": r.durchgelassen, "fahrzeug_km": r.fahrzeug_km.round(), "fahrzeug_h": r.fahrzeug_h.round()}));
    });
    // Ausgabe: je Strecke Einfahrten und mittlere Fahrzeit je Stunde
    let n = netz.strecken.len();
    let mut felder = vec![Field::new("id", DataType::Int64, false)];
    let mut spalten: Vec<ArrayRef> = vec![Arc::new(Int64Array::from_iter_values(0..n as i64))];
    for h in 0..STUNDEN {
        felder.push(Field::new(format!("b{h}"), DataType::UInt32, false));
        spalten.push(Arc::new(UInt32Array::from_iter_values(erg.belastung.iter().map(|b| b[h]))));
    }
    for h in 0..STUNDEN {
        felder.push(Field::new(format!("l{h}"), DataType::UInt32, false));
        spalten.push(Arc::new(UInt32Array::from_iter_values(erg.belastung_lkw.iter().map(|b| b[h]))));
    }
    for h in 0..STUNDEN {
        felder.push(Field::new(format!("t{h}"), DataType::Float32, false));
        spalten.push(Arc::new(Float32Array::from_iter_values(erg.fahrzeit_s.iter().map(|t| t[h]))));
    }
    let batch = RecordBatch::try_new(Arc::new(Schema::new(felder)), spalten)?;
    let mut w = ArrowWriter::try_new(File::create(&a[3])?, batch.schema(), None)?;
    w.write(&batch)?;
    w.close()?;
    if let Some(datei) = arg("--routen") {
        let mut lb = ListBuilder::new(UInt32Builder::new());
        for r in &routen {
            lb.values().append_slice(r);
            lb.append(true);
        }
        let felder = vec![Field::new("id", DataType::Int64, false), Field::new("strecken", DataType::List(Arc::new(Field::new("item", DataType::UInt32, true))), true)];
        let spalten: Vec<ArrayRef> = vec![Arc::new(Int64Array::from_iter_values(fahrten.iter().map(|f| f.id))), Arc::new(lb.finish())];
        let batch = RecordBatch::try_new(Arc::new(Schema::new(felder)), spalten)?;
        let props = parquet::file::properties::WriterProperties::builder().set_compression(parquet::basic::Compression::SNAPPY).build();
        let mut w = ArrowWriter::try_new(File::create(&datei)?, batch.schema(), Some(props))?;
        w.write(&batch)?;
        w.close()?;
    }
    let mit_route = routen.iter().filter(|r| !r.is_empty()).count();
    println!(
        "{}",
        serde_json::json!({"fahrten": fahrten.len(), "mit_route": mit_route, "angekommen": erg.angekommen, "nicht_angekommen": erg.nicht_angekommen,
            "durchgelassen": erg.durchgelassen, "fahrzeug_km": erg.fahrzeug_km.round(), "fahrzeug_h": erg.fahrzeug_h.round(),
            "v_mittel_kmh": (erg.fahrzeug_km / erg.fahrzeug_h.max(1e-9) * 10.0).round() / 10.0, "durchlaeufe": durchlaeufe,
            "verlauf": erg.verlauf, "sekunden": t0.elapsed().as_secs_f32().round()})
    );
    Ok(())
}
