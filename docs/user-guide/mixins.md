# Extend a class or one object

Use `genro_toolbox.mixins` when independent packages contribute methods to the same object. Supply contributions in order. Only the host knows which packages are enabled and how to order them.

## Call an earlier implementation

```python
from genro_toolbox.mixins import instanceMixin


class Quote:
    def total(self, value):
        return value


class Delivery:
    def total(self, value):
        return self.total_(value) + 10


class RoundTrip:
    def total(self, value):
        return self.total_(value) * 2


quote = Quote()
instanceMixin(quote, Delivery)
instanceMixin(quote, RoundTrip)
assert quote.total(5) == 30
assert quote.total_(5) == 15
assert Quote().total(5) == 5
```

The public call enters RoundTrip. Its call to `total_` enters Delivery, whose own call to `total_` reaches Quote. Calling `total_` outside the chain starts at Delivery. An override may omit the call or delegate more than once. Keep signatures compatible at each step.

An ordinary method and its first override use direct calls. From the second override, a ContextVar tracks the active level for each receiver. Returning or raising restores the previous position. Synchronous chains and chains of coroutine methods are tested separately. Mixing both styles, suspended generators, detached child tasks and replacement during active calls are outside the tested contract.

## Choose a target

- `classMixin(Target, Source)` changes Target in place. The first predecessor comes from Target's own class dictionary. Ordinary inherited methods alone do not create a class predecessor.
- `cloneClass(name, Target)` makes a shallow class copy. `clonedClassMixin(Target, Source)` composes on a clone and returns it. Mutable class data remains shared.
- `instanceMixin(obj, Source)` binds methods to obj, including the case where the previous implementation was inherited. It returns the list of installed names. A composed class or holder can serve as the source for another instance.

Use `methods` and `exclude` with lists or comma-separated names. A trailing star matches a prefix. By default the selection omits `js_requires`, `css_requires` and `py_requires`. The instance path accepts `attributes` for explicitly selected data, or `only_callables=False` for public data. Values are assigned by reference.

Use `mangling_th="orders"` to expose `th_struct` as `orders_struct`. A matching mapping takes priority over `prefix`. The optional `suffix` comes last. Renaming a method does not rewrite references inside its body.

## Add independent hooks

```python
from genro_toolbox.mixins import classMixin, customizable, oncalling, oncalled


class View:
    @customizable
    def rows(self, fields):
        fields.append("name")
        return len(fields)


class Permissions:
    @oncalling
    def rows(self, fields):
        if "blocked" in fields:
            return False


class Location:
    @oncalled
    def rows(self, fields, _original_result):
        fields.append("room")


classMixin(View, Permissions)
classMixin(View, Location)
fields = []
assert View().rows(fields) == 1
assert fields == ["name", "room"]
assert View().rows(["blocked"]) is None
```

Both phases run in composition order. Exactly False stops a phase. A veto before the body skips the body and all after hooks. After hooks receive the original arguments and `_original_result`. Stopping that phase preserves the body's return value. Exceptions propagate. Hooks are synchronous. If an override skips the decorated method, its hooks do not run.

## Inspect a collision

The internal debugger view `quote.__mixin_history__["total"]` contains an ordered tuple of unbound implementations in `layers`. Index zero is the original. Inspect each function's module, qualified name and available routing metadata. No numbered attributes are generated. An application-defined `total_` displaced by an override is recorded in `collision`. The generated predecessor takes precedence. Treat this private representation as read-only.

## Host integration

Prefer passing a resolved Python class or instance. Trusted module names and Python file paths support a colon followed by a class name or a wildcard. Class composition also accepts `AS` for a proxy alias. Loading executes Python code. File loading uses the standard library and caches by resolved path. The GenroPy host remains responsible for its own import cache, exceptions, dependency resolution, RPC serialization and SQL trigger ordering. Installing Toolbox alone does not switch an existing GenroPy installation to this module.
