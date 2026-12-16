"""Genro before and after hooks."""

from functools import wraps
from typing import Any


def oncalling(func: Any) -> Any:
    func.mixin_as = f"{func.__name__}_oncalling_#"
    return func


def oncalled(func: Any) -> Any:
    func.mixin_as = f"{func.__name__}_oncalled_#"
    return func


def customizable(func: Any) -> Any:
    """Run hooks in composition order. Only the singleton False stops a phase."""

    @wraps(func)
    def invoke(receiver: Any, *args: Any, **kwargs: Any) -> Any:
        def run(phase: str) -> bool:
            prefix = f"{func.__name__}_{phase}_"
            handlers = (
                getattr(receiver, key)
                for key in dir(receiver)
                if key.startswith(prefix) and not key.endswith("_")
            )
            return all(
                handler(*args, **kwargs) is not False
                for handler in sorted(handlers, key=lambda h: h.__order)
            )

        if not run("oncalling"):
            return None
        result = func(receiver, *args, **kwargs)
        kwargs["_original_result"] = result
        run("oncalled")
        return result

    return invoke
