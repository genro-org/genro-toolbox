"""Per-target history. Only chains of three or more functions need a cursor."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction
from types import MethodType
from typing import Any


@dataclass(frozen=True)
class _History:
    layers: tuple[Any, ...]
    exposed: Any
    collision: Any = None


def history(target: Any) -> dict[str, _History]:
    return getattr(target, "__mixin_history__", {})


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


def install(target: Any, name: str, added: tuple[Any, ...]) -> None:
    is_class = isinstance(target, type)
    records = history(target)
    if "__mixin_history__" not in vars(target):
        records = dict(records)
        target.__mixin_history__ = records
    prior = records.get(name)
    old = vars(target).get(name) if is_class else getattr(target, name, None)
    if prior is None or unbound(old) is not prior.exposed:
        existing = (unbound(old),) if old is not None else ()
        collision = None
    else:
        existing = prior.layers
        collision = prior.collision
    layers = existing + added
    if len(existing) < 2 and len(layers) > 1:
        collision = unbound(getattr(target, name + "_", None))
    if len(layers) == 1:
        current = layers[0]
    else:
        # Keep the original direct dispatch for one override.
        current, previous = (layers[1], layers[0]) if len(layers) == 2 else _dispatch(name, layers)
        setattr(target, name + "_", previous if is_class else MethodType(previous, target))
    setattr(target, name, current if is_class else MethodType(current, target))
    records[name] = _History(layers, current, collision)
