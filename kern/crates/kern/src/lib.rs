//! Simulationskern von stadtsim.
//!
//! Der Kern lädt das Stadtmodell (siehe `stadtsim/schritte/export.py`, Schema 3: Gebäude mit Wohnungen, Haushalte, Personen, Betriebe), hält den Zustand aller Agenten
//! und rechnet ihn in Zeitschritten fort. Jedes Teilsystem (Bevölkerung, Betriebe, Verkehr …) ist ein [`welt::System`],
//! das in jedem Schritt aufgerufen wird. Zufall kommt ausschließlich aus einem Generator mit festem Startwert (Seed),
//! damit jeder Lauf genau wiederholbar ist.

pub mod modell;
pub mod tagesablauf;
pub mod verkehr;
pub mod welt;
pub mod wohnen;
pub mod zeit;

pub use modell::{Betrieb, Gebaeude, Haushalt, HaushaltsTyp, Modell, ModellMeta, Person, Rolle, Wohnung, SCHEMA};
pub use welt::{Kennzahlen, System, Welt, WeltZustand};
pub use zeit::Zeit;
