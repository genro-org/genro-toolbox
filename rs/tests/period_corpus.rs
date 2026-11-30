// The Python and JS suites override the same legacy cases by (text, locale, workdate).
use genro_toolbox::dates::{parse_period, parse_period_with_pivot, Date, PeriodError};
use serde::Deserialize;
use std::collections::HashMap;

#[derive(Deserialize)]
struct Case {
    text: String,
    locale: String,
    workdate: String,
    start: Option<String>,
    end: Option<String>,
    error: Option<serde_json::Value>,
}

impl Case {
    fn key(&self) -> (&str, &str, &str) {
        (&self.text, &self.locale, &self.workdate)
    }
}

#[derive(Deserialize)]
struct Corpus {
    cases: Vec<Case>,
}

#[test]
fn shared_period_corpus() {
    let corpus: Corpus =
        serde_json::from_str(include_str!("../../tests/data/period_parser_corpus.json")).unwrap();
    let overrides: Corpus = serde_json::from_str(include_str!(
        "../../tests/data/period_parser_divergences.json"
    ))
    .unwrap();
    let mut corrections: HashMap<_, _> = overrides.cases.iter().map(|c| (c.key(), c)).collect();
    assert_eq!(
        corrections.len(),
        overrides.cases.len(),
        "duplicate corrections"
    );
    assert_eq!(corpus.cases.len(), 2796);
    let mut failures = Vec::new();
    for original in &corpus.cases {
        let case = corrections.remove(&original.key()).unwrap_or(original);
        let result = parse_period(&case.text, case.workdate.parse().unwrap(), &case.locale);
        let matches = match &result {
            Err(_) => case.error.is_some(),
            Ok(period) => {
                case.error.is_none()
                    && period.start.map(|d| d.to_string()) == case.start
                    && period.end.map(|d| d.to_string()) == case.end
            }
        };
        if !matches {
            failures.push(format!(
                "{:?} -> {result:?}, expected {:?}..{:?} (error {:?})",
                case.key(),
                case.start,
                case.end,
                case.error
            ));
        }
    }
    assert!(
        corrections.is_empty(),
        "found corrections without a corpus case"
    );
    assert!(
        failures.is_empty(),
        "{} discrepancies:\n{}",
        failures.len(),
        failures.join("\n")
    );
}

#[test]
fn pivot_errors_and_calendar_limits() {
    let workdate: Date = "2026-04-15".parse().unwrap();
    let period = parse_period_with_pivot("10/1/26", workdate, "it", 0).unwrap();
    assert_eq!(period.start, Some("1926-01-10".parse().unwrap()));
    assert_eq!(period.start, period.end);
    assert!(matches!(
        parse_period("today", workdate, "fr"),
        Err(PeriodError::UnsupportedLocale(_))
    ));
    assert!(matches!(
        parse_period("oops", workdate, "en"),
        Err(PeriodError::InvalidExpression { .. })
    ));
    assert!(parse_period("today+2147483647", workdate, "en").is_err());
    assert!(parse_period("yesterday", "0001-01-01".parse().unwrap(), "en").is_err());
    assert!(parse_period("tomorrow", "9999-12-31".parse().unwrap(), "en").is_err());
}
