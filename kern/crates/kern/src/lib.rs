//! Simulationskern von stadtsim.
//!
//! Der Kern lädt das Stadtmodell (siehe `stadtsim/schritte/export.py`, Schema 1), hält den Zustand aller Agenten
//! und rechnet ihn in Zeitschritten fort. Jedes Teilsystem (Bevölkerung, Betriebe, Verkehr …) ist ein [`welt::System`],
//! das in jedem Schritt aufgerufen wird. Zufall kommt ausschließlich aus einem Generator mit festem Startwert (Seed),
//! damit jeder Lauf genau wiederholbar ist.

pub mod modell;
pub mod welt;
pub mod zeit;

pub use modell::{Gebaeude, Modell, ModellMeta, SCHEMA};
pub use welt::{Kennzahlen, System, Welt, WeltZustand};
pub use zeit::Zeit;
