//! Mesoskopische Verkehrssimulation (Warteschlangenmodell nach dem Muster von MATSim/QSim, Gawron 1998).
//!
//! Jede gerichtete Strecke ist eine Warteschlange: Ein Fahrzeug darf sie frühestens nach der freien Fahrzeit verlassen,
//! höchstens `kap_h / 3600` Fahrzeuge je Sekunde fließen ab, und die nächste Strecke nimmt nur auf, solange ihr Stauraum
//! (Länge × Fahrstreifen / 7,5 m) nicht voll ist. Steht ein Fahrzeug länger als `stau_max_s` an der Spitze, wird es
//! durchgelassen (Schutz vor Blockaden, wie in MATSim). Routen: kürzeste Wege nach Fahrzeit der Abfahrtsstunde; über
//! mehrere Durchläufe wählt ein Teil der Fahrzeuge neu nach den erlebten Fahrzeiten (Mittelung nach MSA), bis sich ein
//! annähernd stabiler Zustand einstellt (dynamisches Nutzergleichgewicht, vereinfacht).

use rand::seq::SliceRandom;
use rand::{Rng, SeedableRng};
use rand_chacha::ChaCha8Rng;
use rayon::prelude::*;
use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, VecDeque};

pub const STUNDEN: usize = 24;

#[derive(Clone, Debug)]
pub struct Strecke {
    pub von: u32,
    pub nach: u32,
    pub laenge_m: f32,
    pub v_kmh: f32,
    pub kap_h: f32,
    pub streifen: u16,
}

impl Strecke {
    pub fn frei_s(&self) -> f32 {
        (self.laenge_m / (self.v_kmh.max(5.0) / 3.6)).max(1.0)
    }
    fn stauraum(&self) -> f32 {
        (self.laenge_m * self.streifen.max(1) as f32 / 7.5).max(1.0)
    }
}

#[derive(Clone, Debug)]
pub struct Fahrt {
    pub id: i64,
    pub von: u32,
    pub nach: u32,
    pub abfahrt_s: u32,
    /// Pkw-Einheiten: Platz im Stauraum und Anteil an der Abflusskapazität (Pkw 1, Lkw 2)
    pub pe: f32,
    /// Lkw (eigene Zählung der Belastung, für den Vergleich mit den Lkw-Zählungen)
    pub lkw: bool,
}

impl Fahrt {
    pub fn pkw(id: i64, von: u32, nach: u32, abfahrt_s: u32) -> Fahrt {
        Fahrt { id, von, nach, abfahrt_s, pe: 1.0, lkw: false }
    }
}

#[derive(Clone, Debug)]
pub struct Einstellungen {
    pub durchlaeufe: usize,
    pub neuwahl_anteil: f64,
    pub stau_max_s: u32,
    pub ende_s: u32,
    pub seed: u64,
}

impl Default for Einstellungen {
    fn default() -> Self {
        Einstellungen { durchlaeufe: 5, neuwahl_anteil: 0.3, stau_max_s: 120, ende_s: 30 * 3600, seed: 1 }
    }
}

/// Ergebnis eines Durchlaufs: Einfahrten je Strecke und Stunde, mittlere Fahrzeit je Strecke und Stunde.
#[derive(Clone, Debug)]
pub struct Ergebnis {
    pub belastung: Vec<[u32; STUNDEN]>,
    /// davon Lkw
    pub belastung_lkw: Vec<[u32; STUNDEN]>,
    pub fahrzeit_s: Vec<[f32; STUNDEN]>,
    pub angekommen: usize,
    pub nicht_angekommen: usize,
    pub durchgelassen: usize,
    pub fahrzeug_km: f64,
    pub fahrzeug_h: f64,
    pub verlauf: Vec<serde_json::Value>,
}

pub struct Netz {
    pub strecken: Vec<Strecke>,
    /// ausgehende Strecken je Knoten (CSR)
    start: Vec<u32>,
    aus: Vec<u32>,
    pub knoten: usize,
}

impl Netz {
    pub fn neu(strecken: Vec<Strecke>) -> Netz {
        let knoten = strecken.iter().map(|s| s.von.max(s.nach) as usize + 1).max().unwrap_or(0);
        let mut grad = vec![0u32; knoten + 1];
        for s in &strecken {
            grad[s.von as usize + 1] += 1;
        }
        for i in 0..knoten {
            grad[i + 1] += grad[i];
        }
        let mut pos = grad.clone();
        let mut aus = vec![0u32; strecken.len()];
        for (i, s) in strecken.iter().enumerate() {
            aus[pos[s.von as usize] as usize] = i as u32;
            pos[s.von as usize] += 1;
        }
        Netz { strecken, start: grad, aus, knoten }
    }

    /// Kürzeste Wege (Fahrzeit) von einem Knoten zu allen: Vorgänger-Strecke je Knoten.
    fn dijkstra(&self, quelle: u32, kosten: &[f32]) -> Vec<u32> {
        let mut dist = vec![f32::INFINITY; self.knoten];
        let mut vor = vec![u32::MAX; self.knoten];
        let mut heap = BinaryHeap::new();
        dist[quelle as usize] = 0.0;
        heap.push(Reverse((0u64, quelle)));
        while let Some(Reverse((d_bits, k))) = heap.pop() {
            let d = f32::from_bits(d_bits as u32);
            if d > dist[k as usize] {
                continue;
            }
            for &e in &self.aus[self.start[k as usize] as usize..self.start[k as usize + 1] as usize] {
                let s = &self.strecken[e as usize];
                let nd = d + kosten[e as usize];
                if nd < dist[s.nach as usize] {
                    dist[s.nach as usize] = nd;
                    vor[s.nach as usize] = e;
                    heap.push(Reverse((nd.to_bits() as u64, s.nach)));
                }
            }
        }
        vor
    }

    /// Routen für Fahrten (Indizes) nach den Kosten ihrer Abfahrtsstunde; gruppiert nach (Start, Stunde), parallel.
    pub fn routen(&self, fahrten: &[Fahrt], welche: &[usize], kosten_h: &[Vec<f32>]) -> Vec<(usize, Vec<u32>)> {
        let mut gruppen: HashMap<(u32, usize), Vec<usize>> = HashMap::new();
        for &i in welche {
            let h = (fahrten[i].abfahrt_s / 3600) as usize % STUNDEN;
            gruppen.entry((fahrten[i].von, h)).or_default().push(i);
        }
        let gruppen: Vec<_> = gruppen.into_iter().collect();
        gruppen
            .par_iter()
            .flat_map_iter(|((quelle, h), liste)| {
                let vor = self.dijkstra(*quelle, &kosten_h[*h]);
                liste
                    .iter()
                    .map(|&i| {
                        let mut weg = Vec::new();
                        let mut k = fahrten[i].nach;
                        while k != *quelle {
                            let e = vor[k as usize];
                            if e == u32::MAX {
                                weg.clear();
                                break;
                            }
                            weg.push(e);
                            k = self.strecken[e as usize].von;
                        }
                        weg.reverse();
                        (i, weg)
                    })
                    .collect::<Vec<_>>()
            })
            .collect()
    }

    /// Ein Durchlauf der Warteschlangensimulation mit festen Routen.
    pub fn simulieren(&self, fahrten: &[Fahrt], routen: &[Vec<u32>], e: &Einstellungen) -> Ergebnis {
        let n = self.strecken.len();
        let mut warteschlange: Vec<VecDeque<(u32, u32, u32)>> = vec![VecDeque::new(); n]; // (Fahrzeug, bereit_ab, eingefahren)
        let mut besetzt = vec![0f32; n];
        let mut fluss = vec![0f32; n];
        let raum: Vec<f32> = self.strecken.iter().map(|s| s.stauraum()).collect();
        let frei: Vec<u32> = self.strecken.iter().map(|s| s.frei_s().round() as u32).collect();
        let abfluss: Vec<f32> = self.strecken.iter().map(|s| (s.kap_h / 3600.0).max(0.05)).collect();
        let mut belastung = vec![[0u32; STUNDEN]; n];
        let mut belastung_lkw = vec![[0u32; STUNDEN]; n];
        let mut zeit_summe = vec![[0f64; STUNDEN]; n];
        let mut zeit_n = vec![[0u32; STUNDEN]; n];
        let mut pos = vec![0usize; fahrten.len()];
        let mut aktiv = vec![false; n];
        let mut aktive: Vec<u32> = Vec::new();
        let mut reihenfolge: Vec<usize> = (0..fahrten.len()).filter(|&i| !routen[i].is_empty()).collect();
        reihenfolge.sort_by_key(|&i| fahrten[i].abfahrt_s);
        let mut naechste = 0usize;
        let mut warten_start: VecDeque<u32> = VecDeque::new(); // Abfahrten, die auf Platz in der ersten Strecke warten
        let (mut angekommen, mut durchgelassen) = (0usize, 0usize);
        let (mut fkm, mut fh) = (0f64, 0f64);
        let mut verlauf = Vec::new();
        let mut unterwegs = 0usize;
        let einfahren = |f: u32, l: usize, t: u32, ws: &mut Vec<VecDeque<(u32, u32, u32)>>, besetzt: &mut Vec<f32>, belastung: &mut Vec<[u32; STUNDEN]>,
                         belastung_lkw: &mut Vec<[u32; STUNDEN]>, aktiv: &mut Vec<bool>, aktive: &mut Vec<u32>| {
            ws[l].push_back((f, t + frei[l], t));
            let fz = &fahrten[f as usize];
            besetzt[l] += fz.pe;
            let h = ((t / 3600) as usize).min(STUNDEN - 1);
            belastung[l][h] += 1;
            if fz.lkw {
                belastung_lkw[l][h] += 1;
            }
            if !aktiv[l] {
                aktiv[l] = true;
                aktive.push(l as u32);
            }
        };
        let mut t: u32 = 0;
        while t < e.ende_s {
            // Abfahrten dieser Sekunde
            while naechste < reihenfolge.len() && fahrten[reihenfolge[naechste]].abfahrt_s <= t {
                warten_start.push_back(reihenfolge[naechste] as u32);
                naechste += 1;
            }
            let mut noch = VecDeque::new();
            while let Some(f) = warten_start.pop_front() {
                let l = routen[f as usize][0] as usize;
                if besetzt[l] < raum[l] || t.saturating_sub(fahrten[f as usize].abfahrt_s) > e.stau_max_s {
                    einfahren(f, l, t, &mut warteschlange, &mut besetzt, &mut belastung, &mut belastung_lkw, &mut aktiv, &mut aktive);
                    unterwegs += 1;
                } else {
                    noch.push_back(f);
                }
            }
            warten_start = noch;
            // Abfluss je aktiver Strecke
            let mut i = 0;
            while i < aktive.len() {
                let l = aktive[i] as usize;
                fluss[l] = (fluss[l] + abfluss[l]).min(abfluss[l].max(2.0));
                while let Some(&(f, bereit, rein)) = warteschlange[l].front() {
                    let fi = f as usize;
                    let pe = fahrten[fi].pe;
                    if bereit > t || fluss[l] < pe {
                        break;
                    }
                    let r = &routen[fi];
                    let weiter = if pos[fi] + 1 < r.len() { Some(r[pos[fi] + 1] as usize) } else { None };
                    let durchlassen = t.saturating_sub(bereit) > e.stau_max_s;
                    if let Some(nx) = weiter {
                        if besetzt[nx] >= raum[nx] && !durchlassen {
                            break; // Rückstau
                        }
                        if besetzt[nx] >= raum[nx] {
                            durchgelassen += 1;
                        }
                    }
                    warteschlange[l].pop_front();
                    besetzt[l] -= pe;
                    fluss[l] -= pe;
                    let h = ((rein / 3600) as usize).min(STUNDEN - 1);
                    zeit_summe[l][h] += (t - rein) as f64;
                    zeit_n[l][h] += 1;
                    fkm += self.strecken[l].laenge_m as f64 / 1000.0;
                    fh += (t - rein) as f64 / 3600.0;
                    match weiter {
                        Some(nx) => {
                            pos[fi] += 1;
                            einfahren(f, nx, t, &mut warteschlange, &mut besetzt, &mut belastung, &mut belastung_lkw, &mut aktiv, &mut aktive);
                        }
                        None => {
                            angekommen += 1;
                            unterwegs -= 1;
                        }
                    }
                }
                if warteschlange[l].is_empty() {
                    aktiv[l] = false;
                    fluss[l] = 0.0;
                    aktive.swap_remove(i);
                } else {
                    i += 1;
                }
            }
            if t % 3600 == 0 {
                verlauf.push(serde_json::json!({"stunde": t / 3600, "unterwegs": unterwegs, "angekommen": angekommen}));
            }
            if naechste >= reihenfolge.len() && warten_start.is_empty() && aktive.is_empty() {
                break;
            }
            t += 1;
        }
        let fahrzeit_s = (0..n)
            .map(|l| {
                let mut z = [0f32; STUNDEN];
                for h in 0..STUNDEN {
                    z[h] = if zeit_n[l][h] > 0 { (zeit_summe[l][h] / zeit_n[l][h] as f64) as f32 } else { frei[l] as f32 };
                }
                z
            })
            .collect();
        Ergebnis {
            belastung,
            belastung_lkw,
            fahrzeit_s,
            angekommen,
            nicht_angekommen: reihenfolge.len() - angekommen,
            durchgelassen,
            fahrzeug_km: fkm,
            fahrzeug_h: fh,
            verlauf,
        }
    }

    /// Mehrere Durchläufe mit Neuwahl der Routen nach den erlebten Fahrzeiten (MSA).
    pub fn gleichgewicht(&self, fahrten: &[Fahrt], e: &Einstellungen, mut protokoll: impl FnMut(usize, &Ergebnis)) -> (Ergebnis, Vec<Vec<u32>>) {
        let mut rng = ChaCha8Rng::seed_from_u64(e.seed);
        let frei: Vec<f32> = self.strecken.iter().map(|s| s.frei_s()).collect();
        let mut kosten_h: Vec<Vec<f32>> = vec![frei.clone(); STUNDEN];
        let alle: Vec<usize> = (0..fahrten.len()).collect();
        let mut routen = vec![Vec::new(); fahrten.len()];
        for (i, w) in self.routen(fahrten, &alle, &kosten_h) {
            routen[i] = w;
        }
        let mut erg = self.simulieren(fahrten, &routen, e);
        protokoll(1, &erg);
        for k in 2..=e.durchlaeufe {
            // MSA: Kosten = Mittel aus bisherigen und erlebten Fahrzeiten
            let a = 1.0 / k as f32;
            for h in 0..STUNDEN {
                for l in 0..self.strecken.len() {
                    kosten_h[h][l] = (1.0 - a) * kosten_h[h][l] + a * erg.fahrzeit_s[l][h];
                }
            }
            let mut welche: Vec<usize> = alle.iter().copied().filter(|_| rng.gen::<f64>() < e.neuwahl_anteil).collect();
            welche.shuffle(&mut rng);
            for (i, w) in self.routen(fahrten, &welche, &kosten_h) {
                if !w.is_empty() {
                    routen[i] = w;
                }
            }
            erg = self.simulieren(fahrten, &routen, e);
            protokoll(k, &erg);
        }
        (erg, routen)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Zwei Wege von 0 nach 3: kurz über Knoten 1 (Kapazität 600/h), lang über Knoten 2 (2 000/h).
    fn netz() -> Netz {
        let s = |von, nach, laenge_m, kap_h| Strecke { von, nach, laenge_m, v_kmh: 50.0, kap_h, streifen: 1 };
        Netz::neu(vec![s(0, 1, 1000.0, 600.0), s(1, 3, 1000.0, 600.0), s(0, 2, 1500.0, 2000.0), s(2, 3, 1500.0, 2000.0)])
    }

    #[test]
    fn freie_fahrt_nimmt_den_kurzen_weg() {
        let n = netz();
        let f = vec![Fahrt::pkw(0, 0, 3, 8 * 3600)];
        let (e, r) = n.gleichgewicht(&f, &Einstellungen::default(), |_, _| {});
        assert_eq!(e.angekommen, 1);
        assert_eq!(r[0], vec![0, 1]);
        assert!((e.fahrzeug_km - 2.0).abs() < 1e-6);
    }

    #[test]
    fn stau_verlagert_auf_die_umfahrung() {
        let n = netz();
        // 1 500 Fahrzeuge in einer Stunde: mehr als die kurze Strecke abführen kann
        let f: Vec<Fahrt> = (0..1500).map(|i| Fahrt::pkw(i, 0, 3, 8 * 3600 + (i as u32 * 12) / 5)).collect();
        let e = Einstellungen { durchlaeufe: 8, ..Default::default() };
        let (erg, routen) = n.gleichgewicht(&f, &e, |_, _| {});
        assert_eq!(erg.angekommen + erg.nicht_angekommen, 1500);
        assert_eq!(erg.nicht_angekommen, 0);
        let lang = routen.iter().filter(|r| r.first() == Some(&2)).count();
        assert!(lang > 300, "nur {lang} Fahrten auf der Umfahrung");
        let kurz: u32 = erg.belastung[0].iter().sum();
        assert!(kurz as usize + lang == 1500);
    }

    #[test]
    fn lkw_brauchen_mehr_platz_und_werden_getrennt_gezaehlt() {
        let n = Netz::neu(vec![Strecke { von: 0, nach: 1, laenge_m: 1000.0, v_kmh: 50.0, kap_h: 600.0, streifen: 1 }]);
        let dauer = |lkw: bool| {
            let f: Vec<Fahrt> = (0..300).map(|i| Fahrt { id: i, von: 0, nach: 1, abfahrt_s: 8 * 3600, pe: if lkw { 2.0 } else { 1.0 }, lkw }).collect();
            let e = Einstellungen { durchlaeufe: 1, ..Default::default() };
            let (erg, _) = n.gleichgewicht(&f, &e, |_, _| {});
            assert_eq!(erg.angekommen, 300);
            let lkw_n: u32 = erg.belastung_lkw[0].iter().sum();
            assert_eq!(lkw_n, if lkw { 300 } else { 0 });
            erg.fahrzeug_h
        };
        // 300 Fahrzeuge an einer Strecke mit 600/h: als Lkw (2 Pkw-Einheiten) dauert der Abfluss etwa doppelt so lange
        assert!(dauer(true) > 1.6 * dauer(false));
    }
}
