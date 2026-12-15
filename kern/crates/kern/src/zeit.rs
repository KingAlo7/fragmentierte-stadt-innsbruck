//! Simulationszeit in Minuten seit Beginn des Laufs (Tag 0, 00:00).

use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Zeit {
    pub minute: u64,
}

impl Zeit {
    pub const MINUTEN_JE_TAG: u64 = 24 * 60;

    pub fn tag(&self) -> u64 {
        self.minute / Self::MINUTEN_JE_TAG
    }

    /// Uhrzeit als (Stunde, Minute).
    pub fn uhrzeit(&self) -> (u64, u64) {
        let m = self.minute % Self::MINUTEN_JE_TAG;
        (m / 60, m % 60)
    }

    pub fn plus(&self, minuten: u64) -> Zeit {
        Zeit { minute: self.minute + minuten }
    }
}

impl fmt::Display for Zeit {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let (h, m) = self.uhrzeit();
        write!(f, "Tag {} {:02}:{:02}", self.tag(), h, m)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tag_und_uhrzeit() {
        let z = Zeit { minute: 2 * 1440 + 7 * 60 + 30 };
        assert_eq!(z.tag(), 2);
        assert_eq!(z.uhrzeit(), (7, 30));
        assert_eq!(z.to_string(), "Tag 2 07:30");
    }
}
