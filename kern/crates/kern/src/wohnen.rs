//! Wohnungsmarkt über Jahre (Phase F): wer umzieht, wohin, und wie sich Leerstand und Marktmieten ändern.
//!
//! Je Jahr:
//! 1. Umzugswunsch: jeder Haushalt mit seiner Jahreswahrscheinlichkeit (aus der Mietvertragsdauer des Mikrozensus bzw.
//!    Literaturwerten für Eigentümer, vorab je Haushalt berechnet). Ein Teil der Umziehenden verlässt das Gebiet; an ihre
//!    Stelle tritt ein zuziehender Haushalt gleicher Größe (die Bevölkerungsdynamik selbst folgt in Phase H).
//! 2. Die frei werdenden Wohnungen kommen in den Leerstand. Die Umziehenden wählen in zufälliger Reihenfolge per Logit aus
//!    einer Stichprobe freier Wohnungen und ihrer bisherigen (Wohnfläche je Person, Kosten im Verhältnis zum Einkommen,
//!    Lage, Weg zur Arbeit, Abstand zur bisherigen Wohnung, Verbleib in der Gemeinde, Umzugskosten). Gemeinde- und Genossenschaftswohnungen nur für
//!    Haushalte unter der Einkommensgrenze.
//! 3. Wer neu mietet, zahlt die Marktmiete (Mietdauer 0); die Marktmiete jeder Zone folgt dem Leerstand gegenüber dem
//!    Ausgangsjahr (Spielmechanik wie die Nachfrage in Cities: Skylines, hier mit beobachteten Mieten als Start).

use rand::seq::SliceRandom;
use rand::{Rng, SeedableRng};
use rand_chacha::ChaCha8Rng;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Besitz {
    Miete,
    Sozial,
    Eigentum,
    Sonstige,
}

impl Besitz {
    pub fn aus(x: u8) -> Besitz {
        match x {
            1 => Besitz::Sozial,
            2 => Besitz::Eigentum,
            3 => Besitz::Sonstige,
            _ => Besitz::Miete,
        }
    }
    pub fn code(self) -> u8 {
        match self {
            Besitz::Miete => 0,
            Besitz::Sozial => 1,
            Besitz::Eigentum => 2,
            Besitz::Sonstige => 3,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Wohnung {
    pub id: i64,
    pub x: f32,
    pub y: f32,
    /// Zone für die Marktmiete (Verkehrszelle)
    pub zone: u32,
    pub gemeinde: u16,
    pub flaeche: f32,
    /// Index in die Haushalte
    pub haushalt: Option<u32>,
    /// Gemeinde- oder Genossenschaftswohnung
    pub sozial: bool,
    /// bezahlte Nettomiete je m² (bei Sozialwohnungen die Miete der Wohnung)
    pub miete_m2: f32,
    pub marktmiete_m2: f32,
    pub preis_m2: f32,
    /// Lagefaktor (Mittel 1)
    pub lage: f32,
    pub mietdauer: f32,
}

#[derive(Clone, Debug)]
pub struct Haushalt {
    pub id: i64,
    pub personen: u8,
    /// Wahrscheinlichkeit eines Umzugswunsches je Jahr
    pub rate: f32,
    /// Arbeitsort (Meter, Projektion der Stadt)
    pub arbeit: Option<(f32, f32)>,
    /// Nettoeinkommen je Monat (EUR)
    pub einkommen: f32,
    pub besitz: Besitz,
    pub wohnung: Option<u32>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Einstellungen {
    pub jahre: u16,
    pub seed: u64,
    /// freie Wohnungen in der Auswahl je Haushalt
    pub kandidaten: usize,
    pub b_platz: f32,
    pub b_kosten: f32,
    pub b_ueber_budget: f32,
    pub b_lage: f32,
    pub b_arbeit_km: f32,
    /// je km Luftlinie von der bisherigen Wohnung (Ortsbindung: Schule, Freunde, Gewohnheit)
    pub b_distanz_km: f32,
    pub b_gemeinde: f32,
    /// Nutzen des Bleibens (Umzugskosten, Bindung)
    pub b_bleiben: f32,
    pub anteil_weg: f32,
    pub budget_anteil: f32,
    /// Monatliche Belastung je Euro Kaufpreis (Annuität)
    pub annuitaet_monat: f32,
    pub m2_basis: f32,
    pub m2_je_person: f32,
    pub sozial_einkommen_max: f32,
    /// Änderung der Marktmiete je Prozentpunkt Leerstand unter dem Ausgangswert
    pub mietanpassung: f32,
    pub mietanpassung_max: f32,
}

impl Default for Einstellungen {
    fn default() -> Self {
        Einstellungen {
            jahre: 5,
            seed: 1,
            kandidaten: 40,
            b_platz: 2.0,
            b_kosten: 1.5,
            b_ueber_budget: 3.0,
            b_lage: 1.0,
            b_arbeit_km: 0.08,
            b_distanz_km: 0.15,
            b_gemeinde: 0.8,
            b_bleiben: 1.0,
            anteil_weg: 0.3,
            budget_anteil: 0.35,
            annuitaet_monat: 0.0045,
            m2_basis: 40.0,
            m2_je_person: 20.0,
            sozial_einkommen_max: 4500.0,
            mietanpassung: 0.01,
            mietanpassung_max: 0.06,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct Umzug {
    pub jahr: u16,
    /// bisheriger Haushalt (bei Wegzug der weggezogene)
    pub haushalt: i64,
    /// Haushalt in der neuen Wohnung (bei Wegzug der zugezogene)
    pub neu: i64,
    pub von: i64,
    pub nach: i64,
    pub personen: u8,
    /// 0 = innerhalb des Gebiets, 1 = Wegzug aus dem Gebiet und Zuzug
    pub art: u8,
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Jahresbilanz {
    pub jahr: u16,
    pub umzugswunsch: usize,
    pub umzuege: usize,
    pub geblieben: usize,
    pub personen_umgezogen: usize,
    pub innerhalb_gemeinde: usize,
    pub zwischen_gemeinden: usize,
    pub weg_und_zuzug: usize,
    pub leer: usize,
    pub marktmiete_mittel: f32,
    pub miete_mittel: f32,
}

fn gumbel(rng: &mut ChaCha8Rng) -> f32 {
    let u: f32 = rng.gen_range(1e-6..1.0);
    -(-u.ln()).ln()
}

/// Nutzen einer Wohnung für einen Haushalt.
fn nutzen(w: &Wohnung, h: &Haushalt, alt: Option<&Wohnung>, bleiben: bool, e: &Einstellungen) -> f32 {
    let soll = e.m2_basis + e.m2_je_person * (h.personen.max(1) as f32 - 1.0);
    let mut u = -e.b_platz * (w.flaeche / soll).ln().abs();
    let kosten = if bleiben {
        if h.besitz == Besitz::Eigentum { w.preis_m2 * w.flaeche * e.annuitaet_monat * 0.5 } else { w.miete_m2 * w.flaeche }
    } else if h.besitz == Besitz::Eigentum {
        w.preis_m2 * w.flaeche * e.annuitaet_monat
    } else if w.sozial {
        w.miete_m2 * w.flaeche
    } else {
        w.marktmiete_m2 * w.flaeche
    };
    if h.besitz != Besitz::Sonstige {
        let r = kosten.max(1.0) / (e.budget_anteil * h.einkommen.max(300.0));
        u -= e.b_kosten * r.ln() + e.b_ueber_budget * (r - 1.0).max(0.0);
    }
    u += e.b_lage * w.lage.max(0.05).ln();
    if let Some((ax, ay)) = h.arbeit {
        u -= e.b_arbeit_km * ((w.x - ax).hypot(w.y - ay) / 1000.0);
    }
    if let Some(a) = alt {
        if a.gemeinde == w.gemeinde {
            u += e.b_gemeinde;
        }
        u -= e.b_distanz_km * ((w.x - a.x).hypot(w.y - a.y) / 1000.0);
    }
    if bleiben {
        u += e.b_bleiben;
    }
    u
}

/// Freie Wohnungen mit schneller Entnahme.
struct Leerstand {
    liste: Vec<u32>,
    pos: HashMap<u32, usize>,
}

impl Leerstand {
    fn neu() -> Self {
        Leerstand { liste: Vec::new(), pos: HashMap::new() }
    }
    fn rein(&mut self, w: u32) {
        if !self.pos.contains_key(&w) {
            self.pos.insert(w, self.liste.len());
            self.liste.push(w);
        }
    }
    fn raus(&mut self, w: u32) {
        if let Some(i) = self.pos.remove(&w) {
            let letzte = self.liste.pop().unwrap();
            if letzte != w {
                self.liste[i] = letzte;
                self.pos.insert(letzte, i);
            }
        }
    }
}

pub fn simulieren(wohnungen: &mut [Wohnung], haushalte: &mut [Haushalt], e: &Einstellungen) -> (Vec<Umzug>, Vec<Jahresbilanz>) {
    let mut rng = ChaCha8Rng::seed_from_u64(e.seed);
    let mut umzuege = Vec::new();
    let mut bilanz = Vec::new();
    let mut naechste_id = haushalte.iter().map(|h| h.id).max().unwrap_or(0) + 1;
    // Leerstand je Zone im Ausgangsjahr (natürlicher Leerstand, z. B. Nebenwohnsitze)
    let mut zonen_n: HashMap<u32, (f32, f32)> = HashMap::new();
    for w in wohnungen.iter() {
        let z = zonen_n.entry(w.zone).or_default();
        z.0 += 1.0;
        if w.haushalt.is_none() {
            z.1 += 1.0;
        }
    }
    let leer0: HashMap<u32, f32> = zonen_n.iter().map(|(&z, &(n, l))| (z, l / n.max(1.0))).collect();

    for jahr in 1..=e.jahre {
        let mut b = Jahresbilanz { jahr, ..Default::default() };
        let mut frei = Leerstand::neu();
        for (i, w) in wohnungen.iter().enumerate() {
            if w.haushalt.is_none() {
                frei.rein(i as u32);
            }
        }
        // 1. Umzugswunsch, Wegzug und Zuzug
        let mut wollen: Vec<(u32, u32, bool)> = Vec::new(); // (Haushalt, alte Wohnung, zugezogen)
        for (i, h) in haushalte.iter_mut().enumerate() {
            let Some(w) = h.wohnung else { continue };
            if rng.gen::<f32>() >= h.rate {
                continue;
            }
            let weg = rng.gen::<f32>() < e.anteil_weg;
            if weg {
                // ein zuziehender Haushalt gleicher Größe und gleichen Einkommens, Arbeitsort noch unbekannt
                umzuege.push(Umzug { jahr, haushalt: h.id, neu: naechste_id, von: wohnungen[w as usize].id, nach: -1, personen: h.personen, art: 1 });
                h.id = naechste_id;
                naechste_id += 1;
                h.arbeit = None;
            }
            wollen.push((i as u32, w, weg));
            wohnungen[w as usize].haushalt = None;
            frei.rein(w);
        }
        b.umzugswunsch = wollen.len();
        // 2. Wohnungswahl
        wollen.shuffle(&mut rng);
        for &(hi, alt, zugezogen) in &wollen {
            let h = haushalte[hi as usize].clone();
            let alt_w = wohnungen[alt as usize].clone();
            let mut beste: Option<(u32, f32)> = None;
            let pruefen = |wi: u32, u: f32, beste: &mut Option<(u32, f32)>| {
                if beste.map(|(_, bu)| u > bu).unwrap_or(true) {
                    *beste = Some((wi, u));
                }
            };
            if !zugezogen && wohnungen[alt as usize].haushalt.is_none() {
                let u = nutzen(&alt_w, &h, Some(&alt_w), true, e) + gumbel(&mut rng);
                pruefen(alt, u, &mut beste);
            }
            let n = frei.liste.len();
            for _ in 0..e.kandidaten.min(n) {
                let wi = frei.liste[rng.gen_range(0..n)];
                if wi == alt {
                    continue;
                }
                let w = &wohnungen[wi as usize];
                if w.sozial && (h.besitz == Besitz::Eigentum || h.einkommen > e.sozial_einkommen_max) {
                    continue;
                }
                let u = nutzen(w, &h, if zugezogen { None } else { Some(&alt_w) }, false, e) + gumbel(&mut rng);
                pruefen(wi, u, &mut beste);
            }
            // keine passende freie Wohnung: zurück in die alte, sonst irgendeine freie
            let ziel = match beste {
                Some((wi, _)) => wi,
                None if wohnungen[alt as usize].haushalt.is_none() => alt,
                None => match frei.liste.first() {
                    Some(&wi) => wi,
                    None => continue,
                },
            };
            frei.raus(ziel);
            let w = &mut wohnungen[ziel as usize];
            w.haushalt = Some(hi);
            let hh = &mut haushalte[hi as usize];
            hh.wohnung = Some(ziel);
            if ziel == alt && !zugezogen {
                b.geblieben += 1;
                continue;
            }
            // neuer Vertrag
            if hh.besitz != Besitz::Eigentum && hh.besitz != Besitz::Sonstige {
                if w.sozial {
                    hh.besitz = Besitz::Sozial;
                } else {
                    hh.besitz = Besitz::Miete;
                    w.miete_m2 = w.marktmiete_m2;
                }
            }
            w.mietdauer = 0.0;
            b.umzuege += 1;
            b.personen_umgezogen += hh.personen as usize;
            if zugezogen {
                b.weg_und_zuzug += 1;
                umzuege.push(Umzug { jahr, haushalt: hh.id, neu: hh.id, von: -1, nach: w.id, personen: hh.personen, art: 1 });
            } else {
                if alt_w.gemeinde == w.gemeinde {
                    b.innerhalb_gemeinde += 1;
                } else {
                    b.zwischen_gemeinden += 1;
                }
                umzuege.push(Umzug { jahr, haushalt: hh.id, neu: hh.id, von: alt_w.id, nach: w.id, personen: hh.personen, art: 0 });
            }
        }
        // 3. Jahresende: Mietdauer, Marktmieten nach Leerstand
        let mut zonen: HashMap<u32, (f32, f32)> = HashMap::new();
        for w in wohnungen.iter_mut() {
            let z = zonen.entry(w.zone).or_default();
            z.0 += 1.0;
            if w.haushalt.is_none() {
                z.1 += 1.0;
            } else {
                w.mietdauer += 1.0;
            }
        }
        let faktor: HashMap<u32, f32> = zonen
            .iter()
            .map(|(&z, &(n, l))| {
                let d = (leer0.get(&z).copied().unwrap_or(0.0) - l / n.max(1.0)) * 100.0;
                (z, 1.0 + (e.mietanpassung * d).clamp(-e.mietanpassung_max, e.mietanpassung_max))
            })
            .collect();
        let (mut sm, mut sb, mut nb) = (0.0f64, 0.0f64, 0usize);
        for w in wohnungen.iter_mut() {
            let f = faktor[&w.zone];
            w.marktmiete_m2 *= f;
            w.preis_m2 *= f;
            sm += w.marktmiete_m2 as f64;
            if let Some(hi) = w.haushalt {
                if matches!(haushalte[hi as usize].besitz, Besitz::Miete | Besitz::Sozial) {
                    sb += w.miete_m2 as f64;
                    nb += 1;
                }
            } else {
                b.leer += 1;
            }
        }
        b.marktmiete_mittel = (sm / wohnungen.len().max(1) as f64) as f32;
        b.miete_mittel = (sb / nb.max(1) as f64) as f32;
        bilanz.push(b);
    }
    (umzuege, bilanz)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn welt(n_w: usize, n_h: usize) -> (Vec<Wohnung>, Vec<Haushalt>) {
        let w = (0..n_w)
            .map(|i| Wohnung {
                id: i as i64,
                x: (i % 50) as f32 * 100.0,
                y: (i / 50) as f32 * 100.0,
                zone: (i / 100) as u32,
                gemeinde: (i / 500) as u16,
                flaeche: 40.0 + (i % 5) as f32 * 20.0,
                haushalt: if i < n_h { Some(i as u32) } else { None },
                sozial: i % 10 == 0,
                miete_m2: 10.0,
                marktmiete_m2: 12.0,
                preis_m2: 5000.0,
                lage: 1.0,
                mietdauer: 3.0,
            })
            .collect();
        let h = (0..n_h)
            .map(|i| Haushalt { id: i as i64, personen: 1 + (i % 4) as u8, rate: 0.2, arbeit: None, einkommen: 3000.0, besitz: Besitz::Miete, wohnung: Some(i as u32) })
            .collect();
        (w, h)
    }

    #[test]
    fn jeder_haushalt_hat_genau_eine_wohnung() {
        let (mut w, mut h) = welt(1000, 850);
        let e = Einstellungen { jahre: 3, ..Default::default() };
        let (umz, bil) = simulieren(&mut w, &mut h, &e);
        assert_eq!(bil.len(), 3);
        assert!(!umz.is_empty());
        let mut belegt = vec![0; h.len()];
        for x in &w {
            if let Some(hi) = x.haushalt {
                belegt[hi as usize] += 1;
            }
        }
        assert!(belegt.iter().all(|&n| n == 1), "jeder Haushalt genau einmal");
        for (i, hh) in h.iter().enumerate() {
            assert_eq!(w[hh.wohnung.unwrap() as usize].haushalt, Some(i as u32));
        }
        assert_eq!(bil[2].leer, 150);
        // Umzugsrate in der Größenordnung der Wunschrate (ein Teil bleibt)
        let r = bil[0].umzugswunsch as f32 / 850.0;
        assert!((0.15..0.25).contains(&r), "{r}");
    }

    #[test]
    fn gleicher_seed_gleiches_ergebnis() {
        let (mut w1, mut h1) = welt(600, 500);
        let (mut w2, mut h2) = welt(600, 500);
        let e = Einstellungen::default();
        let (u1, _) = simulieren(&mut w1, &mut h1, &e);
        let (u2, _) = simulieren(&mut w2, &mut h2, &e);
        assert_eq!(u1.len(), u2.len());
        assert!(u1.iter().zip(&u2).all(|(a, b)| a.von == b.von && a.nach == b.nach));
    }

    #[test]
    fn marktmiete_aendert_sich_hoechstens_um_die_grenze() {
        let (mut w, mut h) = welt(1000, 900);
        for x in w.iter_mut().skip(900) {
            x.flaeche = 400.0; // freie Wohnungen sind zu groß und teuer: Haushalte bleiben lieber
        }
        let e = Einstellungen { jahre: 1, ..Default::default() };
        let vorher: f32 = w.iter().map(|x| x.marktmiete_m2).sum::<f32>() / 1000.0;
        let (_, bil) = simulieren(&mut w, &mut h, &e);
        assert!(bil[0].marktmiete_mittel <= vorher * 1.07 && bil[0].marktmiete_mittel >= vorher * 0.93);
    }
}
