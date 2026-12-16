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
