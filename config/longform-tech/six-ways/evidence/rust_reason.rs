//! HTTP reason phrases.

use std::cmp::Ordering;

pub const UNKNOWN: &str = "Unknown";

/// Known status codes, sorted by code so that [`lookup`] can binary search.
const REASONS: [(u16, &str); 15] = [
    (200, "OK"),
    (201, "Created"),
    (204, "No Content"),
    (301, "Moved Permanently"),
    (302, "Found"),
    (304, "Not Modified"),
    (400, "Bad Request"),
    (401, "Unauthorized"),
    (403, "Forbidden"),
    (404, "Not Found"),
    (409, "Conflict"),
    (429, "Too Many Requests"),
    (500, "Internal Server Error"),
    (502, "Bad Gateway"),
    (503, "Service Unavailable"),
];

/// Returns the reason phrase for `code`, or `None` if it is not in the table.
///
/// The search is written by hand because the specification asks for it.
pub fn lookup(code: u16) -> Option<&'static str> {
    let mut low = 0;
    let mut high = REASONS.len();
    while low < high {
        let middle = low + (high - low) / 2;
        let (candidate, reason) = REASONS[middle];
        match candidate.cmp(&code) {
            Ordering::Equal => return Some(reason),
            Ordering::Less => low = middle + 1,
            Ordering::Greater => high = middle,
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn table_is_strictly_ascending() {
        assert!(REASONS.is_sorted_by(|a, b| a.0 < b.0));
    }

    #[test]
    fn agrees_with_a_linear_scan_for_every_code() {
        for code in 0..=1000 {
            let expected = REASONS.iter().find(|entry| entry.0 == code);
            assert_eq!(lookup(code), expected.map(|entry| entry.1), "code {code}");
        }
    }

    #[test]
    fn finds_first_middle_and_last() {
        assert_eq!(lookup(200), Some("OK"));
        assert_eq!(lookup(401), Some("Unauthorized"));
        assert_eq!(lookup(503), Some("Service Unavailable"));
        assert_eq!(lookup(418), None);
    }
}
