//! Prüft den Kern gegen das eingecheckte Stadtmodell von Innsbruck.

use rand::Rng;
use rand_chacha::ChaCha8Rng;
use stadtsim_kern::{HaushaltsTyp, Modell, System, Welt, WeltZustand};
use std::path::PathBuf;

fn ordner() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../staedte/innsbruck/modell")
}

#[test]
fn modell_laden() {
    let m = Modell::laden(ordner()).expect("Modell laden");
    assert_eq!(m.meta.schema, 3);
    assert_eq!(m.meta.name, "Innsbruck");
    let soll = m.meta.kennzahlen["gebaeude"].as_u64().unwrap() as usize;
    assert_eq!(m.gebaeude.len(), soll);
    // Rohdaten werden mit „berührt das Gebiet“ geladen: Bezugspunkte dürfen bis ~500 m außerhalb liegen
    let t = 0.005;
    let (w, s, o, n) = (m.meta.bbox[0] - t, m.meta.bbox[1] - t, m.meta.bbox[2] + t, m.meta.bbox[3] + t);
    assert!(m.gebaeude.iter().all(|g| g.lon >= w && g.lon <= o && g.lat >= s && g.lat <= n), "alle Gebäude im Gebiet");
    assert!(m.gebaeude.iter().any(|g| g.nutzung == "wohnen"));
    // Phase B: synthetische Bevölkerung, jede Person gehört zu einem Haushalt, Größen stimmen
    assert_eq!(m.personen.len() as u64, m.meta.kennzahlen["personen"].as_u64().unwrap());
    let mut je_hh = std::collections::HashMap::new();
    for p in &m.personen {
        *je_hh.entry(p.haushalt).or_insert(0i16) += 1;
    }
    assert!(m.haushalte.iter().all(|h| je_hh.get(&h.id) == Some(&h.groesse)), "Haushaltsgröße = Personen im Haushalt");
    let wohnungen: i64 = m.gebaeude.iter().map(|g| g.wohnungen as i64).sum();
    let privat = m.haushalte.iter().filter(|h| h.typ != HaushaltsTyp::Anstalt).count() as i64;
    assert!(privat <= wohnungen, "nicht mehr Haushalte als Wohnungen");
    // Phase C: Betriebe, jede Person mit Betrieb arbeitet dort, kein Betrieb ist überbelegt
    assert_eq!(m.betriebe.len() as u64, m.meta.kennzahlen["betriebe"].as_u64().unwrap());
    let mut belegt = std::collections::HashMap::new();
    for p in m.personen.iter().filter(|p| p.betrieb >= 0) {
        assert_eq!(p.status, "erwerbstaetig");
        *belegt.entry(p.betrieb).or_insert(0i32) += 1;
    }
    assert!(m.betriebe.iter().all(|b| belegt.get(&b.id).copied().unwrap_or(0) == b.besetzt && b.besetzt + b.einpendler == b.arbeitsplaetze));
}

/// Ein Testsystem, das Zufall verbraucht: gleicher Seed muss gleiche Ergebnisse geben.
struct Wuerfel {
    summe: u64,
}
impl System for Wuerfel {
    fn name(&self) -> &'static str {
        "wuerfel"
    }
    fn schritt(&mut self, _z: &mut WeltZustand, _dt: u64, rng: &mut ChaCha8Rng) {
        self.summe += rng.gen_range(1..=6);
    }
    fn kennzahlen(&self, _z: &WeltZustand) -> std::collections::BTreeMap<String, f64> {
        [("summe".to_string(), self.summe as f64)].into()
    }
}

fn lauf(seed: u64) -> stadtsim_kern::Kennzahlen {
    let mut w = Welt::neu(Modell::laden(ordner()).unwrap(), seed);
    w.system_hinzufuegen(Box::new(Wuerfel { summe: 0 }));
    for _ in 0..(24 * 4) {
        w.schritt(15);
    }
    w.kennzahlen()
}

#[test]
fn gleicher_seed_gleiches_ergebnis() {
    let a = lauf(42);
    assert_eq!(a, lauf(42));
    assert_ne!(a.werte["wuerfel.summe"], lauf(7).werte["wuerfel.summe"]);
    assert_eq!(a.zeit_text, "Tag 1 00:00");
}
