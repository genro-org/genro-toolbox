"""Class and instance composition for Genro applications."""

from __future__ import annotations

import inspect
import os
from collections.abc import Iterator
from functools import cache
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from itertools import count
from pathlib import Path
from types import FunctionType, MethodType, ModuleType
from typing import Any

from ..decorators import extract_kwargs
from ._dispatch import history, install, unbound
from ._hooks import customizable, oncalled, oncalling

__all__ = [
    "classMixin",
    "cloneClass",
    "clonedClassMixin",
    "instanceMixin",
    "customizable",
    "oncalling",
    "oncalled",
]

_DEFAULT = "js_requires,css_requires,py_requires"
_ORDER = count()
_RESERVED = set(dir(type)) | {"__weakref__", "__onmixin__", "__mixin_history__", "__mixin_source__"}
_CLASS_SKIP = _RESERVED | {"__on_class_mixin__", "__py_requires__", "proxy"}
_INSTANCE_SKIP = _RESERVED | {"mixin", "proxy_class", "proxy_class_"}


class _Proxy:
    def __init__(self, main: Any):
        self.main = main


def cloneClass(name: str, source_class: type) -> type:
    """Shallow copy class members, keeping each clone's method index independent."""
    fields = {
        k: v
        for k, v in vars(source_class).items()
        if k not in {"__dict__", "__weakref__", "__doc__", "__module__"}
    }
    if "__mixin_history__" in fields:
        fields["__mixin_history__"] = dict(history(source_class))
    return type(name, source_class.__bases__, fields)


def clonedClassMixin(
    target_class: type,
    source_class: Any,
    methods: Any = None,
    only_callables: bool = True,
    exclude: Any = _DEFAULT,
    **kwargs: Any,
) -> type:
    result = cloneClass("CustomResource", target_class)
    classMixin(result, source_class, methods, only_callables, exclude, **kwargs)
    return result


@cache
def _load_file(path: Path) -> ModuleType:
    spec = spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(str(path))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sources(address: str) -> Iterator[Any]:
    drive, rest = os.path.splitdrive(address)
    path, _, member = rest.partition(":")
    path = drive + path
    module = _load_file(Path(path).resolve()) if path.endswith(".py") else import_module(path)
    if member and member != "*":
        source = getattr(module, member, None)
        if source is not None:
            yield source
    else:
        for key in dir(module):
            item = getattr(module, key)
            if not key.startswith("__") and getattr(item, "__module__", None) == module.__name__:
                yield item


def _names(value: Any) -> Any:
    return value.split(",") if isinstance(value, str) else value or ()


def _matches(name: str, patterns: Any) -> bool:
    return any(name == p or (p.endswith("*") and name.startswith(p[:-1])) for p in patterns)


def _members(source: Any, methods: Any, exclude: Any, skip: set[str]) -> Iterator[str]:
    include, omit = _names(methods), _names(exclude)
    generated = {name + "_" for name, record in history(source).items() if len(record.layers) > 1}
    for name in dir(source):
        if name in skip or name in generated or _matches(name, omit):
            continue
        if not include or _matches(name, include):
            yield name


def _routed(func: Any, source: Any, proxy: Any = None) -> Any:
    # Never attach destination-specific routing to a shared function.
    if not isinstance(func, FunctionType):
        return func
    copy = FunctionType(
        func.__code__, func.__globals__, func.__name__, func.__defaults__, func.__closure__
    )
    vars(copy).update(vars(func))
    vars(copy)["__mixin_origin__"] = getattr(func, "__mixin_origin__", func)
    for attr in ("__kwdefaults__", "__qualname__", "__doc__", "__module__", "__annotations__"):
        setattr(copy, attr, getattr(func, attr))
    for attr in ("__mixin_pkg", "__mixin_path"):
        setattr(copy, attr, getattr(source, attr, None) or getattr(func, attr, None))
    if proxy:
        vars(copy)["proxy_name"] = proxy
    return copy


def _add(target: Any, source: Any, key: str, name: str, func: Any, proxy: Any = None) -> str | None:
    pattern = getattr(func, "mixin_as", "")
    if "#" in pattern:
        hook = _routed(func, source, proxy)
        if not hasattr(hook, "__order"):
            name = pattern.replace("#", str(id(func)))
            hook.__order = next(_ORDER)
        if hasattr(target, name):
            return None
        functions = (hook,)
    else:
        record = history(source).get(key)
        # A host may explicitly rebind a method between composition passes.
        originals = record.layers if record and record.exposed is func else (func,)
        functions = tuple(_routed(f, source, proxy) for f in originals)
    install(target, name, functions)
    return name


def _defined(cls: type, key: str) -> Iterator[Any]:
    # The legacy source walk is depth first, even for diamond inheritance.
    if key in vars(cls):
        yield vars(cls)[key]
    for base in cls.__bases__:
        yield from _defined(base, key)


def classMixin(
    target_class: type,
    source_class: Any,
    methods: Any = None,
    only_callables: bool = True,
    exclude: Any = _DEFAULT,
    *,
    seen_sources: set[Any] | None = None,
    **kwargs: Any,
) -> None:
    """Process each dependency once. Sibling roots may share a traversal set."""
    if seen_sources is None:
        seen_sources = set()
    if source_class is None:
        return
    if isinstance(source_class, str):
        path, _, alias = source_class.partition(" AS ")
        for src in _sources(path.strip()):
            if alias:
                if not hasattr(src, "is_proxy"):
                    raise ValueError(f"{src.__name__} is not a proxy")
                aliased: Any = cloneClass(src.__name__, src)
                aliased.__mixin_source__ = src
                aliased.proxy_name = alias.strip()
                src = aliased
            classMixin(
                target_class,
                src,
                methods,
                only_callables,
                exclude,
                seen_sources=seen_sources,
                **kwargs,
            )
        return
    src = source_class
    identity = (vars(src).get("__mixin_source__", src), getattr(src, "proxy_name", None))
    if identity in seen_sources:
        return
    seen_sources.add(identity)
    if hasattr(src, "__py_requires__"):
        for dependency in src.__py_requires__(target_class, **kwargs):
            classMixin(
                target_class,
                dependency,
                methods,
                only_callables,
                exclude,
                seen_sources=seen_sources,
                **kwargs,
            )
    proxy = getattr(src, "proxy_name", None) or getattr(src, "proxy", None)
    if proxy is True:
        proxy = src.__name__.lower()
    if proxy:
        attr = proxy + "_proxyclass"
        if attr not in vars(target_class):
            base = getattr(target_class, attr, getattr(target_class, "proxy_class", _Proxy))
            setattr(target_class, attr, cloneClass("CustomProxy", base))
        target_class = getattr(target_class, attr)
    for key in _members(src, methods, exclude, _CLASS_SKIP):
        if only_callables and not callable(getattr(src, key)):
            continue
        member = next(_defined(src, key))
        if isinstance(member, FunctionType):
            alias = getattr(member, "mixin_as", key)
            _add(target_class, src, key, key if "#" in alias else alias, member, proxy)
        else:
            if key in vars(target_class):
                setattr(target_class, key + "_", vars(target_class)[key])
            setattr(target_class, key, member)
    if hasattr(src, "__on_class_mixin__"):
        src.__on_class_mixin__(target_class, **kwargs)


def _instance_name(
    key: str, func: Any, prefix: str | None, suffix: str | None, mapping: dict[str, str]
) -> str:
    name = getattr(func, "instance_mixin_as", key)
    head, sep, tail = key.partition("_")
    if sep and mapping.get(head):
        prefix, key = mapping[head], tail
    if prefix:
        name = f"{prefix}_{key}"
    return f"{name}_{suffix}" if suffix else name


@extract_kwargs(mangling=True)
def instanceMixin(
    obj: Any,
    source: Any,
    methods: Any = None,
    attributes: Any = None,
    only_callables: bool = True,
    exclude: Any = _DEFAULT,
    prefix: str | None = None,
    suffix: str | None = None,
    mangling_kwargs: Any = None,
    _mixined: list[str] | None = None,
    **kwargs: Any,
) -> list[str] | None:
    """Bind selected methods to one receiver and return the accumulated names."""
    if source is None:
        return None
    names = [] if _mixined is None else _mixined
    if isinstance(source, str):
        for src in _sources(source):
            instanceMixin(
                obj,
                src,
                methods=methods,
                attributes=attributes,
                only_callables=only_callables,
                exclude=exclude,
                prefix=prefix,
                suffix=suffix,
                mangling_kwargs=mangling_kwargs,
                _mixined=names,
                **kwargs,
            )
        return names
    proxies = {k for k in dir(source) if k.endswith("_proxyclass")}
    for attr in sorted(proxies):
        cls = getattr(source, attr)
        proxy = cls(obj)
        for key in sorted(set(dir(cls)) - _INSTANCE_SKIP):
            method = inspect.getattr_static(cls, key)
            if isinstance(method, FunctionType):
                setattr(proxy, key, MethodType(_routed(method, source), proxy))
        setattr(obj, attr.removesuffix("_proxyclass"), proxy)
    for key in _members(source, methods, exclude, _INSTANCE_SKIP | proxies):
        member = getattr(source, key)
        if callable(member):
            func = unbound(member)
            name = _instance_name(key, func, prefix, suffix, mangling_kwargs)
            installed = _add(obj, source, key, name, func)
            if installed:
                names.append(installed)
    if not only_callables:
        attributes = [
            k
            for k in dir(source)
            if not k.startswith("_")
            and k not in _names(exclude)
            and not callable(getattr(source, k))
        ]
    for attr in _names(attributes):
        if hasattr(source, attr):
            setattr(obj, attr, getattr(source, attr))
    if hasattr(source, "__onmixin__"):
        unbound(source.__onmixin__)(obj, _mixinsource=source, **kwargs)
    return names
