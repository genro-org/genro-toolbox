"""Contract tests for the two Genro composition paths."""

import asyncio
import gc
import inspect
import weakref
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from genro_toolbox.mixins import (
    classMixin,
    cloneClass,
    clonedClassMixin,
    customizable,
    instanceMixin,
    oncalled,
    oncalling,
)


class Target:
    pass


class Original:
    def calculate(self, x, *, scale=1):
        return x * scale


class A:
    def calculate(self, x, *, scale=1):
        return self.calculate_(x, scale=scale) + 10


class B:
    def calculate(self, x, *, scale=1):
        return self.calculate_(x, scale=scale) * 2


def compose(kind, *sources):
    dest = type("Resource", (), {}) if kind == "class" else Target()
    for source in sources:
        (classMixin if kind == "class" else instanceMixin)(dest, source)
    return dest


@pytest.mark.parametrize("kind", ["class", "instance"])
def test_history_and_transfer(kind):
    source = compose(kind, Original, A, B)
    target = source() if kind == "class" else source
    assert target.calculate(5) == 30
    assert target.calculate_(5) == 15
    assert target.calculate(5, scale=2) == 40
    assert str(inspect.signature(target.calculate)) == "(x, *, scale=1)"
    for dest in (Target(), type("Resource", (), {})):
        if isinstance(dest, type):
            classMixin(dest, source if kind == "class" else Original)
            if kind == "instance":
                classMixin(dest, A)
                classMixin(dest, B)
            dest = dest()
        else:
            assert instanceMixin(dest, source) == ["calculate"]
        assert dest.calculate(5) == 30
        assert not hasattr(dest, "calculate__")
        assert not hasattr(dest, "calculate_replaced_0")


def test_collision_and_inheritance():
    class Child(Original):
        def calculate_(self, x):
            return 100

    child = Child()
    instanceMixin(child, A)
    assert child.calculate(1) == 11
    assert Child().calculate_(1) == 100
    assert child.__mixin_history__["calculate"].collision.__name__ == "calculate_"
    cls = type("Child", (Original,), {})
    classMixin(cls, A)
    assert not hasattr(cls, "calculate_")


def test_reentry_exception_and_cleanup():
    class Repeat:
        def calculate(self, x, *, scale=1):
            if x == 0:
                raise ValueError
            if x == 2:
                return self.calculate(1) + self.calculate_(1)
            return self.calculate_(x) + self.calculate_(x)

    obj = compose("instance", Original, Repeat, B)
    with pytest.raises(ValueError):
        obj.calculate(0)
    assert obj.calculate(2) == 10
    assert obj.calculate_(1) == 2
    ref = weakref.ref(obj)
    del obj
    gc.collect()
    assert ref() is None


def test_threads():
    barrier = Barrier(2)

    class Mid:
        def calculate(self, x, *, scale=1):
            barrier.wait(timeout=5)
            return self.calculate_(x) + 10

    obj = compose("instance", Original, Mid, B)
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(obj.calculate, [1, 2])) == [22, 24]


def test_tasks():
    class Base:
        async def f(self, x):
            return x

    class First:
        async def f(self, x):
            await asyncio.sleep(0)
            return 1 + await self.f_(x)

    class Last:
        async def f(self, x):
            await asyncio.sleep(0)
            return 2 * await self.f_(x)

    obj = compose("instance", Base, First, Last)

    async def run():
        assert await asyncio.gather(obj.f(2), obj.f(3)) == [6, 8]
        assert await obj.f_(4) == 5

    asyncio.run(run())


def test_hooks():
    calls = []

    class Owner:
        @customizable
        def run(self, x):
            calls.append("body")
            return x * 2

    class Before:
        @oncalling
        def run(self, x):
            calls.append("before")
            return False if x < 0 else 0

    class After:
        @oncalled
        def run(self, x, _original_result=None):
            calls.append(_original_result)
            return False

    class Other:
        @oncalled
        def run(self, x, **kwargs):
            calls.append("skipped")

    for kind in ("instance", "class"):
        obj = Target()
        source = compose(kind, Owner, Before, Before, After, Other)
        instanceMixin(obj, source)
        instanceMixin(obj, source, methods="run_on*")
        assert obj.run(3) == 6
        assert obj.run(-2) is None
        assert calls == ["before", "body", 6, "before"]
        calls.clear()


def test_clone_filters_callbacks_and_attributes():
    events = []

    class Extra:
        value = 1

        def th_x(self):
            return self.value

        def th_y(self):
            return 2

        @classmethod
        def __py_requires__(cls, target, **kwargs):
            return [Original]

        @classmethod
        def __on_class_mixin__(cls, target, **kwargs):
            events.append(target)

    resource = clonedClassMixin(Target, Extra, only_callables=False, exclude="th_y")
    assert resource().th_x() == 1 and not hasattr(resource, "th_y")
    assert resource().calculate(5) == 5 and not hasattr(Target, "calculate")
    clone = cloneClass("Clone", resource)
    classMixin(clone, A)
    assert clone().calculate(5) == 15 and resource().calculate(5) == 5
    assert len(resource.__mixin_history__["calculate"].layers) == 1
    assert events == [resource]

    class More:
        value = 9
        _private = 4

        def __onmixin__(self, _mixinsource, site):
            events.append((_mixinsource, site))

        def th_x(self):
            return self.value

        def other(self):
            return 8

        other.instance_mixin_as = "alias"

    obj = Target()
    acc = []
    assert (
        instanceMixin(
            obj,
            More,
            only_callables=False,
            methods=["th_*"],
            mangling_th="one",
            suffix="pkg",
            site=42,
            _mixined=acc,
        )
        is acc
    )
    assert acc == ["one_x_pkg"] and obj.one_x_pkg() == 9
    assert events[-1] == (More, 42)
    assert not hasattr(obj, "_private")
    instanceMixin(obj, More, methods="other", attributes="_private,missing", site=None)
    assert obj.alias() == 8 and obj._private == 4
    instanceMixin(obj, More, methods="other", prefix="test", site=None)
    assert obj.test_other() == 8
    assert instanceMixin(obj, None) is None
    assert classMixin(Target, None) is None


def test_proxy_and_routes(tmp_path):
    module = tmp_path / "sample.py"
    module.write_text(
        "class Items:\n    proxy=True\n    is_proxy=True\n    def rpc_name(self):return self.main\n"
    )
    src = compose("class", str(module) + ":Items AS menu", str(module) + ":Items")
    assert src.items_proxyclass.rpc_name.proxy_name == "items"
    one, two = Target(), Target()
    for obj, path in ((one, "a"), (two, "b")):
        setattr(src, "__mixin_path", path)
        instanceMixin(obj, src)
    assert one.menu.rpc_name() is one
    assert getattr(one.menu.rpc_name, "__mixin_path") == "a"
    assert getattr(two.menu.rpc_name, "__mixin_path") == "b"
    assert one.menu.rpc_name.proxy_name == "menu"
    with pytest.raises(ValueError):
        classMixin(src, "tests.test_mixins:A AS bad")
    assert instanceMixin(one, "tests.test_mixins:missing") == []


def test_wildcard_file(tmp_path):
    module = tmp_path / "plain.py"
    module.write_text("class Source:\n    def ping(self):return 7\n")
    obj = Target()
    assert instanceMixin(obj, str(module) + ":*") == ["ping"]
    assert obj.ping() == 7


def test_legacy_class_lookup():
    class Root:
        value = 5

        def key(self):
            return "root"

    class Left(Root):
        pass

    class Right(Root):
        def key(self):
            return "right"

    class Diamond(Left, Right):
        pass

    cls = type("Example", (), {"value": 1})
    classMixin(cls, Diamond, only_callables=False)
    assert cls().key() == "root"
    assert cls.value_ == 1 and cls.value == 5

    class Fields:
        @staticmethod
        def ping():
            return 42

        @property
        def label(self):
            return "ok"

    classMixin(cls, Fields, only_callables=False)
    assert cls.ping() == 42 and cls().label == "ok"


def test_nested_receivers_and_bottom():
    class Start:
        def calculate(self, x, **kw):
            if x < 0:
                return self.calculate_(x)
            return x

    class Middle:
        def calculate(self, x, **kw):
            if x == 3:
                return self.other.calculate_(2)
            return self.calculate_(x) + 10

    cls = compose("class", Start, Middle, B)
    first, second = cls(), cls()
    first.other = second
    assert first.calculate(3) == 24
    with pytest.raises(AttributeError, match="earlier implementation"):
        first.calculate(-1)


def test_other_base_and_reused_proxy():
    class Part:
        proxy = "shared"
        label = "part"

        def first(self):
            return 1

    class Second:
        proxy = "shared"

        def last(self):
            return 2

    class Combined(Target, Original):
        pass

    cls = compose("class", Combined)
    classMixin(cls, Part, only_callables=False)
    classMixin(cls, Second)
    obj = Target()
    instanceMixin(obj, cls)
    assert obj.shared.label == "part"
    assert obj.shared.first() + obj.shared.last() == 3
    assert obj.calculate(3) == 3


def test_bad_spec(monkeypatch, tmp_path):
    monkeypatch.setattr("genro_toolbox.mixins.spec_from_file_location", lambda *_: None)
    with pytest.raises(ImportError):
        instanceMixin(Target(), str(tmp_path / "missing.py"))


def test_callable_instance_member():
    class Callable:
        def __call__(self, owner):
            return owner

    class Source:
        run = Callable()

    obj = Target()
    instanceMixin(obj, Source)
    assert obj.run() is obj


def test_child_class_does_not_replace_base_history():
    parent = compose("class", Original, A)

    class Child(parent):
        pass

    class Replacement:
        def calculate(self, x):
            return 3

    classMixin(Child, Replacement)
    assert len(Child.__mixin_history__["calculate"].layers) == 1
    assert parent().calculate(5) == 15
    assert Child().calculate(5) == 3


def test_async_reentry_and_cancellation():
    class Start:
        async def f(self, x):
            return x

    class Mid:
        async def f(self, x):
            if x == 0:
                raise asyncio.CancelledError
            if x == 2:
                return await self.f(1)
            return await self.f_(x) + 1

    class Top:
        async def f(self, x):
            return await self.f_(x) * 2

    async def run():
        obj = compose("instance", Start, Mid, Top)
        with pytest.raises(asyncio.CancelledError):
            await obj.f(0)
        assert await obj.f(2) == 8
        assert await obj.f_(1) == 2

    asyncio.run(run())


def test_explicit_rebinding_supersedes_stored_history():
    """GenroPy converts package declarations to bound methods on the holder."""
    from types import MethodType

    holder = compose("instance", Original, A, B)
    holder.calculate = MethodType(lambda self, x, **kw: x + 7, holder)
    receiver = Target()
    instanceMixin(receiver, holder)
    assert receiver.calculate(2) == 9
    assert not hasattr(receiver, "calculate_")
    instanceMixin(holder, B)
    assert holder.calculate(2) == 18


@pytest.mark.parametrize("value", ["plain", None, 0, False, lambda: 7])
def test_instance_preserves_existing_value(value):
    target = Target()
    target.calculate = value
    instanceMixin(target, Original)
    assert target.calculate_ is value
    assert target.calculate(3) == 3


def test_prebound_and_free_callables_survive_dispatch_and_transfer():
    class Other:
        def calculate(self, x, **kwargs):
            return self.offset + x

    other = Other()
    other.offset = 4
    for original in (other.calculate, lambda x, **kwargs: x + 4):
        target = Target()
        target.calculate = original
        instanceMixin(target, A)
        assert target.calculate_ is original
        assert target.calculate(1) == 15
        instanceMixin(target, B)
        assert target.calculate(1) == 30
        receiver = Target()
        instanceMixin(receiver, target)
        instanceMixin(receiver, target)
        assert len(receiver.__mixin_history__["calculate"].layers) == 3
        assert receiver.calculate(1) == 30


@pytest.mark.parametrize("kind", ["class", "instance"])
def test_repeat_only_skips_identical_top_layers(kind):
    dest = compose(kind, Original, A, A)
    obj = dest() if kind == "class" else dest
    assert obj.calculate(1) == 11
    apply = classMixin if kind == "class" else instanceMixin
    apply(dest, B)
    apply(dest, A)
    assert obj.calculate(1) == 32
    source = compose("class", Original, A, B)
    apply(dest, source)
    apply(dest, source)
    assert len(dest.__mixin_history__["calculate"].layers) == 7


def test_repeat_keeps_distinct_routes_and_manual_rebinding():
    first = type("First", (A,), {"__mixin_path": "one"})
    second = type("Second", (A,), {"__mixin_path": "two"})
    target = compose("instance", Original, first, second)
    assert target.calculate(1) == 21
    target.calculate = lambda x, **kw: 8
    instanceMixin(target, second)
    assert target.calculate(1) == 18


def test_dependency_order_is_local_to_one_composition():
    events = []

    class Shared(Original):
        @classmethod
        def __on_class_mixin__(cls, target):
            events.append(target)

    class Left(A):
        @classmethod
        def __py_requires__(cls, target):
            yield Shared

    class Right(B):
        @classmethod
        def __py_requires__(cls, target):
            yield Shared

    class Root:
        @classmethod
        def __py_requires__(cls, target):
            yield Left
            yield Right

    first = compose("class", Root)
    second = compose("class", Root)
    assert events == [first, second]
    assert first().calculate(1) == second().calculate(1) == 22


def test_repeated_application_stays_direct():
    target = Target()
    for _ in range(1000):
        instanceMixin(target, Original)
    assert len(target.__mixin_history__["calculate"].layers) == 1
    assert not hasattr(target, "calculate_")
    assert target.calculate(5) == 5


def test_reused_bound_method_and_route_scope():
    from types import MethodType

    target = Target()
    original = MethodType(Original.calculate, target)
    target.calculate = original
    instanceMixin(target, A)
    assert target.calculate_ is original
    instanceMixin(target, type("Extra", (A,), {"__mixin_pkg": "extra"}))
    assert target.calculate(2) == 22


def test_distinct_proxy_aliases_in_one_traversal(tmp_path):
    module = tmp_path / "proxy.py"
    module.write_text("class Items:\n    is_proxy = True\n    proxy = True\n")
    seen = set()
    cls = type("Resource", (), {})
    for alias in ("one", "two", "one"):
        classMixin(cls, f"{module}:Items AS {alias}", seen_sources=seen)
    assert len(seen) == 2
    assert cls.one_proxyclass is not cls.two_proxyclass


@pytest.mark.parametrize("kind", ["class", "instance"])
def test_generator_protocol_and_interleaved_iterations(kind):
    class Source:
        def rows(self, tag):
            try:
                try:
                    value = yield ("base", tag)
                except ValueError:
                    value = "handled"
                yield value
                return 42
            finally:
                self.closed.append(tag)

    class Middle:
        def rows(self, tag):
            result = yield from self.rows_(tag)
            yield ("middle", result)

    class Outer:
        def rows(self, tag):
            yield from self.rows_(tag)
            yield ("outer", tag)

    dest = compose(kind, Source, Middle, Outer)
    obj = dest() if kind == "class" else dest
    obj.closed = []
    first, second = obj.rows(1), obj.rows(2)
    assert next(first) == ("base", 1)
    assert inspect.isgeneratorfunction(obj.rows)
    assert not inspect.isgeneratorfunction(obj.rows_)
    # A suspended base layer must not affect a fresh predecessor lookup.
    assert list(obj.rows_(3)) == [("base", 3), None, ("middle", 42)]
    assert next(second) == ("base", 2)
    assert first.send(7) == 7
    assert second.throw(ValueError()) == "handled"
    assert list(first) == [("middle", 42), ("outer", 1)]
    assert list(second) == [("middle", 42), ("outer", 2)]
    abandoned = obj.rows(4)
    next(abandoned)
    abandoned.close()
    failed = obj.rows(5)
    next(failed)
    with pytest.raises(RuntimeError, match="abort"):
        failed.throw(RuntimeError("abort"))
    assert obj.closed == [3, 1, 2, 4, 5]
    assert list(obj.rows_(6))[-1] == ("middle", 42)


@pytest.mark.parametrize("kind", ["class", "instance"])
def test_generator_predecessor_captured_before_iteration(kind):
    class Source:
        def rows(self):
            yield "original"

    class Middle:
        def rows(self):
            yield self.rows_()

    class Outer:
        def rows(self):
            yield from self.rows_()

    dest = compose(kind, Source, Middle, Outer)
    obj = dest() if kind == "class" else dest
    (deferred,) = obj.rows()
    assert list(deferred) == ["original"]


def test_generator_close_runs_in_its_own_layer():
    class Source:
        def rows(self):
            yield "source"

    class Middle:
        def rows(self):
            try:
                yield "middle"
            finally:
                self.finalized = next(self.rows_())

    class Outer:
        def rows(self):
            yield from self.rows_()

    obj = compose("instance", Source, Middle)
    assert obj.rows.__func__.__code__ is Middle.rows.__code__
    assert obj.rows_.__func__.__code__ is Source.rows.__code__
    instanceMixin(obj, Outer)
    iterator = obj.rows()
    assert next(iterator) == "middle"
    iterator.close()
    assert obj.finalized == "source"
