//! HTTP status codes and their reason phrases.

/// Known codes, sorted ascending so that [`reason`] can binary search them.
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

/// Reason phrase for codes missing from the table.
pub const UNKNOWN: &str = "Unknown";

/// Looks up the reason phrase for `code`.
///
/// The binary search is written by hand because the specification asks for it.
pub fn reason(code: u16) -> Option<&'static str> {
    let mut low = 0;
    let mut high = REASONS.len();
    while low < high {
        let middle = low + (high - low) / 2;
        let (candidate, phrase) = REASONS[middle];
        if candidate == code {
            return Some(phrase);
        }
        if candidate < code {
            low = middle + 1;
        } else {
            high = middle;
        }
    }
    None
}

/// Parses a status code: exactly three digits, from 100 to 599.
pub fn parse_code(text: &[u8]) -> Option<u16> {
    match text {
        [hundreds @ b'1'..=b'5', tens @ b'0'..=b'9', ones @ b'0'..=b'9'] => {
            let digit = |byte: &u8| u16::from(byte - b'0');
            Some(digit(hundreds) * 100 + digit(tens) * 10 + digit(ones))
        }
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn table_is_sorted() {
        assert!(REASONS.windows(2).all(|pair| pair[0].0 < pair[1].0));
    }

    #[test]
    fn finds_exactly_the_codes_in_the_table() {
        for code in 0..=1000 {
            let expected = REASONS.iter().find(|entry| entry.0 == code);
            assert_eq!(reason(code), expected.map(|entry| entry.1), "code {code}");
        }
    }

    #[test]
    fn parses_only_three_digit_codes_in_range() {
        assert_eq!(parse_code(b"100"), Some(100));
        assert_eq!(parse_code(b"404"), Some(404));
        assert_eq!(parse_code(b"599"), Some(599));
        for text in ["", "99", "099", "600", "0200", "2000", "+20", "20x", " 200"] {
            assert_eq!(parse_code(text.as_bytes()), None, "{text:?}");
        }
    }
}
