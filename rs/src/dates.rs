//! Natural-language periods in Italian and English, relative to an explicit workdate.
//!
//! ```
//! use genro_toolbox::dates::{parse_period, Date};
//! let date = |y, m, d| Date::from_ymd_opt(y, m, d).unwrap();
//! let period = parse_period("mese scorso", date(2026, 4, 15), "it")?;
//! assert_eq!(period.start, Some(date(2026, 3, 1)));
//! assert_eq!(period.end, Some(date(2026, 3, 31)));
//! # Ok::<(), genro_toolbox::dates::PeriodError>(())
//! ```
pub use chrono::NaiveDate as Date;
use chrono::{Datelike, TimeDelta};
use serde::Deserialize;
use std::{collections::BTreeMap, fmt, sync::LazyLock};

#[derive(Debug, PartialEq, Eq)]
pub struct DatePeriod {
    pub start: Option<Date>,
    pub end: Option<Date>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum PeriodError {
    UnsupportedLocale(String),
    InvalidContext,
    InvalidExpression { text: String, locale: String },
}

impl fmt::Display for PeriodError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedLocale(locale) => write!(f, "Unsupported period locale {locale:?}"),
            Self::InvalidContext => {
                f.write_str("Expected a workdate in years 1–9999 and a year pivot in 0–99")
            }
            Self::InvalidExpression { text, locale } => {
                write!(f, "Unrecognized period {text:?} for locale {locale:?}")
            }
        }
    }
}
impl std::error::Error for PeriodError {}

#[derive(Deserialize)]
struct Dictionary {
    months: BTreeMap<String, u32>,
    quarters: BTreeMap<String, u32>,
    weekdays: BTreeMap<String, i64>,
    keywords: BTreeMap<String, Vec<String>>,
    date_order: BTreeMap<String, String>,
}

static EN: LazyLock<Dictionary> = LazyLock::new(|| {
    serde_json::from_str(include_str!(
        "../../src/genro_toolbox/dates/locales/en.json"
    ))
    .expect("valid English period dictionary")
});
static IT: LazyLock<Dictionary> = LazyLock::new(|| {
    serde_json::from_str(include_str!(
        "../../src/genro_toolbox/dates/locales/it.json"
    ))
    .expect("valid Italian period dictionary")
});

struct Parser<'a> {
    dict: &'a Dictionary,
    order: &'a str,
    workdate: Date,
    pivot: u8,
}

#[derive(Copy, Clone)]
enum Bound {
    Open,
    Day(Date),
    Month { year: Option<i32>, month: u32 },
}

fn civil(year: i32, month: u32, day: u32) -> Option<Date> {
    if !(1..=9999).contains(&year) {
        return None;
    }
    Date::from_ymd_opt(year, month, day)
}

fn month_edge(year: i32, month: u32, end: bool) -> Option<Date> {
    let first = civil(year, month, 1)?;
    if !end {
        return Some(first);
    }
    let (y, m) = if month == 12 {
        (year + 1, 1)
    } else {
        (year, month + 1)
    };
    Date::from_ymd_opt(y, m, 1)?.pred_opt()
}

fn digits(s: &str, min: usize, max: usize) -> bool {
    (min..=max).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_digit())
}

impl Parser<'_> {
    fn phrases(&self, key: &str) -> impl Iterator<Item = &str> {
        self.dict.keywords[key]
            .iter()
            .chain(&EN.keywords[key])
            .map(String::as_str)
    }

    fn keyword(&self, key: &str, text: &str) -> bool {
        self.phrases(key).any(|phrase| phrase == text)
    }

    fn bounds<'a>(&self, text: &'a str) -> Option<(&'a str, &'a str)> {
        fn pair<'a>(text: &'a str, sep: &str) -> Option<(&'a str, &'a str)> {
            let (left, right) = text.split_once(sep)?;
            (!right.contains(sep)).then(|| (left.trim(), right.trim()))
        }
        if text.contains(';') {
            return pair(text, ";");
        }
        if self.keyword("no_period", text) {
            return Some(("", ""));
        }
        let strip_word = |word: &str| text.strip_prefix(word)?.strip_prefix(' ');
        if let Some(end) = self.phrases("to").find_map(strip_word) {
            return Some(("", end.trim()));
        }
        let from = self.phrases("from").find_map(strip_word);
        for word in self.phrases("to") {
            let separator = format!(" {word} ");
            if text.contains(&separator) {
                return pair(from.unwrap_or(text), &separator);
            }
        }
        Some(match from {
            Some(start) => (start.trim(), ""),
            None => (text, text),
        })
    }

    fn year(&self, token: &str) -> Option<i32> {
        if !digits(token, 2, 4) || token.len() == 3 {
            return None;
        }
        let year = token.parse::<i32>().ok()?;
        if token.len() == 4 {
            return Some(year);
        }
        let lowest = self.workdate.year() + i32::from(self.pivot) - 100;
        Some(lowest + (year - lowest).rem_euclid(100))
    }

    fn day_offset(&self, days: i64) -> Option<Date> {
        let date = self
            .workdate
            .checked_add_signed(TimeDelta::try_days(days)?)?;
        (1..=9999).contains(&date.year()).then_some(date)
    }

    fn relative(&self, text: &str, end: bool) -> Option<Date> {
        let (body, offset) = match text.rfind(['+', '-']) {
            Some(pos) => {
                let number = text[pos + 1..].trim();
                if !digits(number, 1, usize::MAX) {
                    return None;
                }
                let offset = number.parse::<i32>().ok()?;
                (
                    text[..pos].trim_end(),
                    if text.as_bytes()[pos] == b'-' {
                        -i64::from(offset)
                    } else {
                        i64::from(offset)
                    },
                )
            }
            None => (text, 0),
        };
        for (day, week, month, shift) in [
            ("today", "this_week", "this_month", 0),
            ("yesterday", "last_week", "last_month", -1),
            ("tomorrow", "next_week", "next_month", 1),
        ] {
            let n = offset + shift;
            if self.keyword(day, body) {
                return self.day_offset(n);
            }
            if self.keyword(week, body) {
                let weekday = i64::from(self.workdate.weekday().num_days_from_monday());
                return self.day_offset(n * 7 - weekday + if end { 6 } else { 0 });
            }
            if self.keyword(month, body) {
                let index =
                    i64::from(self.workdate.year()) * 12 + i64::from(self.workdate.month0()) + n;
                return month_edge(
                    index.div_euclid(12).try_into().ok()?,
                    (index.rem_euclid(12) + 1) as u32,
                    end,
                );
            }
        }
        None
    }

    fn quarter(&self, text: &str, end: bool) -> Option<Bound> {
        self.dict
            .quarters
            .iter()
            .filter_map(|(name, number)| {
                let year = if text == name {
                    None
                } else {
                    let rest = text
                        .strip_prefix(name)
                        .or_else(|| text.strip_suffix(name))?;
                    Some(self.year(rest.trim())?)
                };
                Some((
                    name.len(),
                    Bound::Month {
                        year,
                        month: number * 3 - if end { 0 } else { 2 },
                    },
                ))
            })
            .max_by_key(|(len, _)| *len)
            .map(|(_, bound)| bound)
    }

    fn month_number(&self, word: &str) -> Option<u32> {
        self.dict.months.get(word).copied().or_else(|| {
            let n = word.strip_prefix('m')?;
            if !digits(n, 1, 2) {
                return None;
            }
            n.parse().ok().filter(|n| (1..=12).contains(n))
        })
    }

    fn named_month(&self, words: &[&str]) -> Option<Bound> {
        let (i, month) = words
            .iter()
            .enumerate()
            .find_map(|(i, w)| Some((i, self.month_number(w)?)))?;
        let year = self.workdate.year();
        let (before, after) = (&words[..i], &words[i + 1..]);
        let month_year = match (before, after) {
            ([], []) => None,
            ([word], []) | ([], [word]) if self.keyword("last", word) => {
                Some(year - i32::from(month > self.workdate.month()))
            }
            ([word], []) | ([], [word]) if self.keyword("next", word) => {
                Some(year + i32::from(month < self.workdate.month()))
            }
            ([], [token]) => Some(self.year(token)?),
            ([day], []) if digits(day, 1, 2) => {
                return civil(year, month, day.parse().ok()?).map(Bound::Day)
            }
            ([day], [yr]) | ([], [day, yr]) if digits(day, 1, 2) => {
                return civil(self.year(yr)?, month, day.parse().ok()?).map(Bound::Day);
            }
            _ => return None,
        };
        Some(Bound::Month {
            year: month_year,
            month,
        })
    }

    fn numeric(&self, text: &str) -> Option<Date> {
        let iso: Vec<_> = text.split('-').collect();
        if let [y, m, d] = iso.as_slice() {
            if digits(y, 4, 4) && digits(m, 2, 2) && digits(d, 2, 2) {
                return civil(y.parse().ok()?, m.parse().ok()?, d.parse().ok()?);
            }
        }
        let compact = digits(text, 6, 6) || digits(text, 8, 8);
        let parts: Vec<_> = if compact {
            let mut start = 0;
            self.order
                .bytes()
                .map(|letter| {
                    let width = if letter == b'Y' { text.len() - 4 } else { 2 };
                    start += width;
                    &text[start - width..start]
                })
                .collect()
        } else {
            let separator = ['/', '-', '.', ' '];
            if text.starts_with(separator) || text.ends_with(separator) {
                return None;
            }
            text.split(separator).filter(|p| !p.is_empty()).collect()
        };
        if parts.len() != 3 {
            return None;
        }
        let part = |letter| self.order.find(letter).map(|i| parts[i]);
        let year = self.year(part('Y')?)?;
        let (m, d) = (part('M')?, part('D')?);
        if !digits(m, 1, 2) || !digits(d, 1, 2) {
            return None;
        }
        let (mut month, mut day) = (m.parse().ok()?, d.parse().ok()?);
        if !compact && month > 12 && day <= 12 {
            std::mem::swap(&mut month, &mut day);
        }
        civil(year, month, day)
    }

    fn bound(&self, text: &str, end: bool) -> Option<Bound> {
        if text.is_empty() {
            return Some(Bound::Open);
        }
        let words: Vec<_> = text
            .split_whitespace()
            .filter(|w| !self.keyword("articles", w))
            .collect();
        let text = words.join(" ");
        if let Some(year) = self.year(&text) {
            return civil(year, if end { 12 } else { 1 }, if end { 31 } else { 1 }).map(Bound::Day);
        }
        self.relative(&text, end)
            .map(Bound::Day)
            .or_else(|| self.quarter(&text, end))
            .or_else(|| self.named_month(&words))
            .or_else(|| {
                let weekday = self.dict.weekdays.get(&text)?;
                self.day_offset(weekday - i64::from(self.workdate.weekday().num_days_from_monday()))
                    .map(Bound::Day)
            })
            .or_else(|| self.numeric(&text).map(Bound::Day))
    }

    fn period(&self, text: &str) -> Option<DatePeriod> {
        let normalized = text.trim().to_lowercase().replace(',', "");
        let (left, right) = self.bounds(&normalized)?;
        let end = self.bound(right, true)?;
        let start = match self.bound(left, false)? {
            Bound::Open => None,
            Bound::Day(date) => Some(date),
            Bound::Month { year, month } => {
                let mut year = year.unwrap_or(self.workdate.year());
                let anchor = match end {
                    Bound::Day(d) => Some((d.year(), d.month())),
                    Bound::Month {
                        year: Some(y),
                        month: m,
                    } => Some((y, m)),
                    _ => None,
                };
                if let Some((y, m)) = anchor {
                    year = year.min(y);
                    if year == y && month > m {
                        year -= 1;
                    }
                }
                Some(civil(year, month, 1)?)
            }
        };
        let end = match end {
            Bound::Open => None,
            Bound::Day(date) => Some(date),
            Bound::Month { year, month } => {
                let mut year = year.unwrap_or(self.workdate.year());
                if let Some(start) = start {
                    year = year.max(start.year());
                    if year == start.year() && start.month() > month {
                        year += 1;
                    }
                }
                Some(month_edge(year, month, true)?)
            }
        };
        Some(DatePeriod { start, end })
    }
}

/// Parse both inclusive bounds. An absent bound leaves that side of the period open.
pub fn parse_period(text: &str, workdate: Date, locale: &str) -> Result<DatePeriod, PeriodError> {
    parse_period_with_pivot(text, workdate, locale, 20)
}

/// Interpret two-digit years in the century ending just before workdate.year + pivot.
pub fn parse_period_with_pivot(
    text: &str,
    workdate: Date,
    locale: &str,
    pivot: u8,
) -> Result<DatePeriod, PeriodError> {
    if !(1..=9999).contains(&workdate.year()) || pivot > 99 {
        return Err(PeriodError::InvalidContext);
    }
    let (language, region) = locale.split_once(['-', '_']).unwrap_or((locale, ""));
    let dict = match language.to_ascii_lowercase().as_str() {
        "en" => &*EN,
        "it" => &*IT,
        _ => return Err(PeriodError::UnsupportedLocale(locale.to_owned())),
    };
    let order = dict
        .date_order
        .get(&region.to_ascii_uppercase())
        .unwrap_or(&dict.date_order["default"]);
    Parser {
        dict,
        order,
        workdate,
        pivot,
    }
    .period(text)
    .ok_or_else(|| PeriodError::InvalidExpression {
        text: text.to_owned(),
        locale: locale.to_owned(),
    })
}
