//! Die Welt: Zustand aller Agenten, Zeitschleife und Teilsysteme.

use crate::modell::{Betrieb, Gebaeude, Haushalt, Modell, ModellMeta, Person};
use crate::zeit::Zeit;
use rand::SeedableRng;
use rand_chacha::ChaCha8Rng;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// Alles, was die Teilsysteme lesen und ändern.
pub struct WeltZustand {
    pub zeit: Zeit,
    pub gebaeude: Vec<Gebaeude>,
    pub haushalte: Vec<Haushalt>,
    pub personen: Vec<Person>,
    pub betriebe: Vec<Betrieb>,
}

/// Ein Teilsystem der Simulation (Bevölkerung, Betriebe, Verkehr …). Es bekommt in jedem Schritt den Zustand,
/// die Schrittweite in Minuten und den gemeinsamen Zufallsgenerator.
pub trait System: Send {
    fn name(&self) -> &'static str;
    fn schritt(&mut self, zustand: &mut WeltZustand, dt_min: u64, rng: &mut ChaCha8Rng);
    /// Kennzahlen dieses Teilsystems für Anzeige und Zeitreihen.
    fn kennzahlen(&self, _zustand: &WeltZustand) -> BTreeMap<String, f64> {
        BTreeMap::new()
    }
}

/// Kennzahlen eines Zeitpunkts; daraus entstehen Zeitreihen und die Anzeige in der App.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Kennzahlen {
    pub zeit: Zeit,
    pub zeit_text: String,
    pub seed: u64,
    pub werte: BTreeMap<String, f64>,
}

pub struct Welt {
    pub meta: ModellMeta,
    pub zustand: WeltZustand,
    pub seed: u64,
    rng: ChaCha8Rng,
    systeme: Vec<Box<dyn System>>,
}

impl Welt {
    pub fn neu(modell: Modell, seed: u64) -> Welt {
        Welt {
            meta: modell.meta,
            zustand: WeltZustand { zeit: Zeit::default(), gebaeude: modell.gebaeude, haushalte: modell.haushalte, personen: modell.personen, betriebe: modell.betriebe },
            seed,
            rng: ChaCha8Rng::seed_from_u64(seed),
            systeme: Vec::new(),
        }
    }

    pub fn system_hinzufuegen(&mut self, s: Box<dyn System>) {
        self.systeme.push(s);
    }

    /// Einen Zeitschritt rechnen: alle Teilsysteme in fester Reihenfolge, dann die Uhr weiterstellen.
    pub fn schritt(&mut self, dt_min: u64) {
        for s in self.systeme.iter_mut() {
            s.schritt(&mut self.zustand, dt_min, &mut self.rng);
        }
        self.zustand.zeit = self.zustand.zeit.plus(dt_min);
    }

    pub fn kennzahlen(&self) -> Kennzahlen {
        let z = &self.zustand;
        let mut werte = BTreeMap::new();
        werte.insert("gebaeude".into(), z.gebaeude.len() as f64);
        werte.insert("bgf_m2".into(), z.gebaeude.iter().map(|g| g.bgf_m2).sum());
        werte.insert("wohnungen".into(), z.gebaeude.iter().map(|g| g.wohnungen as f64).sum());
        werte.insert("haushalte".into(), z.haushalte.len() as f64);
        werte.insert("personen".into(), z.personen.len() as f64);
        werte.insert("betriebe".into(), z.betriebe.len() as f64);
        werte.insert("arbeitsplaetze".into(), z.betriebe.iter().map(|b| b.arbeitsplaetze as f64).sum());
        werte.insert("erwerbstaetige".into(), z.personen.iter().filter(|p| p.status == "erwerbstaetig").count() as f64);
        if !z.personen.is_empty() {
            werte.insert("alter_mittel".into(), z.personen.iter().map(|p| p.alter as f64).sum::<f64>() / z.personen.len() as f64);
        }
        for s in &self.systeme {
            for (k, v) in s.kennzahlen(z) {
                werte.insert(format!("{}.{}", s.name(), k), v);
            }
        }
        Kennzahlen { zeit: z.zeit, zeit_text: z.zeit.to_string(), seed: self.seed, werte }
    }

    /// Zufallsgenerator für Systeme außerhalb der Schleife (z. B. Synthese beim Start).
    pub fn rng(&mut self) -> &mut ChaCha8Rng {
        &mut self.rng
    }
}
