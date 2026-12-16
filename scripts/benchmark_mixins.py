"""Measure instance composition separately from repeated calls.

Run with PYTHONPATH=src for Toolbox. Pass --genropy in an environment
containing the GenroPy checkout to compare its public entry point.
"""

import argparse
import gc
import platform
from collections.abc import Callable
from statistics import median
from timeit import repeat
from typing import Any


class Target:
    pass


class Original:
    def value(self, x: int) -> int:
        return x + 1


class Extra:
    def value(self: Any, x: int) -> int:
        return self.value_(x) + 1


def measure(mix: Callable[..., Any], depth: int) -> None:
    def build() -> Any:
        obj = Target()
        mix(obj, Original)
        for _ in range(depth):
            mix(obj, Extra)
        return obj

    obj = build()
    try:
        result = obj.value(0)
    except RecursionError:
        print(depth, "RecursionError")
        return
    if result != depth + 1:
        raise AssertionError((depth, result))

    gc.collect()
    calls = 100_000 if depth < 2 else 12_000
    latency = median(repeat("obj.value(1)", globals={"obj": obj}, number=calls, repeat=9))
    composition = median(repeat(build, number=120, repeat=9))
    print(depth, round(latency * 1e9 / calls, 1), round(composition * 1e6 / 120, 1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--genropy", action="store_true", help="use installed GenroPy")
    if parser.parse_args().genropy:
        from gnr.core import gnrlang as provider
    else:
        from genro_toolbox import mixins as provider

    print(platform.python_version(), provider.__file__)
    print("overrides call_ns composition_us")
    for depth in (0, 1, 2, 5):
        measure(provider.instanceMixin, depth)


if __name__ == "__main__":
    main()
