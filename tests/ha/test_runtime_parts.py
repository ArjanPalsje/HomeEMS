"""The runtime is put together from parts (custom_components/homeems/parts) that share one namespace."""

from __future__ import annotations

from collections import defaultdict

from custom_components.homeems.runtime import HomeEMSRuntime


def test_no_part_replaces_a_name_of_another_part() -> None:
    """Two parts with a method of the same name: the first one silently takes the place of the other, which then gets
    other arguments or another answer than it expects."""
    where = defaultdict(list)
    for cls in HomeEMSRuntime.__mro__[:-1]:
        for name in vars(cls):
            if not (name.startswith("__") and name.endswith("__")):
                where[name].append(cls.__name__)
    assert {name: classes for name, classes in where.items() if len(classes) > 1} == {}
