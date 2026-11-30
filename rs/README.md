# genro-toolbox

Shared Rust utilities for the Genro ecosystem. This crate is the Rust part of
[genro-toolbox](https://github.com/genro-org/genro-toolbox). The Python package
and the JavaScript package `@genrojs/toolbox` live in the same repository.

## Named arguments

`kw!` and `Kwargs` give ordered named arguments. A method that takes `Kwargs<V>`
chooses the value type. The macro keeps the argument order and evaluates each
expression once. It rejects a repeated keyword name at compile time.

## Periods

Enable the `dates` feature for `genro_toolbox::dates::parse_period(text, workdate, locale)`.
The function returns inclusive optional bounds. It reads the Italian and English
dictionaries of the Python implementation. The crate ships a copy of these
dictionaries in `locales/`, and the repository CI checks that the copies match.

## License

Apache-2.0.
