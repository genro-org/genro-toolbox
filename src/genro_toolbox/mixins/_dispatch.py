"""Per-target history. Only chains of three or more functions need a cursor."""

from __future__ import annotations

from collections.abc import Generator
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction, isgeneratorfunction
from types import MethodType
from typing import Any

_MISSING = object()


@dataclass(frozen=True)
class _Existing:
    """An instance value that must never be rebound to a new receiver."""

    value: Any

    def __call__(self, receiver: Any, /, *args: Any, **kwargs: Any) -> Any:
        return self.value(*args, **kwargs)


@dataclass(frozen=True)
class _History:
    layers: tuple[Any, ...]
    exposed: Any
    collision: Any = None


def history(target: Any) -> dict[str, _History]:
    return getattr(target, "__mixin_history__", {})


def _drive_generator(
    gen: Generator[Any, Any, Any], active: ContextVar[tuple | None], key: int, index: int
) -> Generator[Any, Any, Any]:
    """Run each generator step in its layer, never suspending with an active token."""
    resume: Any = gen.send
    argument: Any = None
    while True:
        token = active.set((key, index, active.get()))
        try:
            item = resume(argument)
        except StopIteration as done:
            return done.value
        finally:
            active.reset(token)
        try:
            argument = yield item
            resume = gen.send
        except GeneratorExit:
            token = active.set((key, index, active.get()))
            try:
                gen.close()
            finally:
                active.reset(token)
            raise
        except BaseException as error:
            resume, argument = gen.throw, error


def _dispatch(name: str, layers: tuple[Any, ...]) -> tuple[Any, Any]:
    # The public entry is implicit. Track only a descent or a re-entry.
    # A linked immutable cursor lets nested receivers share the class methods.
    active: ContextVar[tuple | None] = ContextVar(name, default=None)
    top = len(layers) - 1

    def predecessor(cursor: tuple | None, key: int) -> int:
        while cursor is not None:
            if cursor[0] == key:
                if cursor[1] == 0:
                    raise AttributeError(f"{name} has no earlier implementation")
                return int(cursor[1]) - 1
            cursor = cursor[2]
        return top - 1

    if all(isgeneratorfunction(layer) for layer in layers):

        @wraps(layers[top])
        def generate(receiver: Any, /, *args: Any, **kwargs: Any) -> Generator[Any, Any, Any]:
            gen = layers[top](receiver, *args, **kwargs)
            return (yield from _drive_generator(gen, active, id(receiver), top))

        @wraps(layers[top - 1])
        def earlier(receiver: Any, /, *args: Any, **kwargs: Any) -> Generator[Any, Any, Any]:
            # Resolve now, even if iteration starts after the caller has returned.
            key = id(receiver)
            index = predecessor(active.get(), key)
            gen = layers[index](receiver, *args, **kwargs)
            return _drive_generator(gen, active, key, index)

        return generate, earlier

    def entry(previous: bool) -> Any:
        original = layers[top - int(previous)]
        if iscoroutinefunction(original):

            @wraps(original)
            async def invoke_async(receiver: Any, /, *args: Any, **kwargs: Any) -> Any:
                cursor = active.get()
                if not previous and cursor is None:
                    return await original(receiver, *args, **kwargs)
                key = id(receiver)
                index = predecessor(cursor, key) if previous else top
                token = active.set((key, index, cursor))
                try:
                    return await layers[index](receiver, *args, **kwargs)
                finally:
                    active.reset(token)

            return invoke_async

        @wraps(original)
        def invoke(receiver: Any, /, *args: Any, **kwargs: Any) -> Any:
            cursor = active.get()
            if not previous and cursor is None:
                return original(receiver, *args, **kwargs)
            key = id(receiver)
            index = predecessor(cursor, key) if previous else top
            token = active.set((key, index, cursor))
            try:
                return layers[index](receiver, *args, **kwargs)
            finally:
                active.reset(token)

        return invoke

    return entry(False), entry(True)


def unbound(member: Any) -> Any:
    return member.__func__ if isinstance(member, MethodType) else member


def _same_layer(left: Any, right: Any) -> bool:
    if left is right:
        return True
    return getattr(left, "__mixin_origin__", left) is getattr(
        right, "__mixin_origin__", right
    ) and all(
        getattr(left, attr, None) == getattr(right, attr, None)
        for attr in ("__mixin_pkg", "__mixin_path", "proxy_name")
    )


def install(target: Any, name: str, added: tuple[Any, ...]) -> None:
    is_class = isinstance(target, type)
    records = history(target)
    if "__mixin_history__" not in vars(target):
        records = dict(records)
        target.__mixin_history__ = records
    prior = records.get(name)
    old = vars(target).get(name, _MISSING) if is_class else getattr(target, name, _MISSING)
    bound_here = isinstance(old, MethodType) and old.__self__ is target
    if prior is None or not (is_class or bound_here) or unbound(old) is not prior.exposed:
        existing: tuple[Any, ...] = ()
        if old is not _MISSING:
            existing = (unbound(old) if is_class or bound_here else _Existing(old),)
        collision = None
    else:
        existing = prior.layers
        collision = prior.collision
        if len(existing) >= len(added) and all(
            _same_layer(left, right)
            for left, right in zip(existing[-len(added) :], added, strict=True)
        ):
            return
    layers = existing + added
    if len(existing) < 2 and len(layers) > 1:
        collision = unbound(getattr(target, name + "_", None))
    if len(layers) == 1:
        current = layers[0]
    else:
        # Keep the original direct dispatch for one override.
        current, previous = (layers[1], layers[0]) if len(layers) == 2 else _dispatch(name, layers)
        if bound_here and len(layers) == 2:
            previous = old
        elif isinstance(previous, _Existing):
            previous = previous.value
        elif not is_class:
            previous = MethodType(previous, target)
        setattr(target, name + "_", previous)
    setattr(target, name, current if is_class else MethodType(current, target))
    records[name] = _History(layers, current, collision)
