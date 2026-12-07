#
# Copyright The NOMAD Authors.
#
# This file is part of NOMAD. See https://nomad-lab.eu for further info.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
"""
Equations between the quantities of a section, written once in the schema, from which
`normalize` fills in the quantities that are missing.

A relation is a method of the section, marked with `@relation` and the quantities it
connects. It returns the value of the quantity `solve_for` and never writes:

    class SolutionComponent(...):
        @relation('mass', 'volume', 'density')
        def r1(self, solve_for):
            \"\"\"m = ρ · V\"\"\"
            match solve_for:
                case 'mass':
                    return self.density * self.volume
                case 'volume':
                    return self.mass / self.density
                case 'density':
                    return self.mass / self.volume

    def normalize(self, archive, logger):
        entered = populated(self)
        derive_values(self, entered, logger)

What a schema typically uses:

- `relation`: marks a method as a relation, optionally in a `group`.
- `populated`: the quantities that have a value, to record what was entered.
- `derive_values`: fills in what the relations of a section, or of several sections
  that depend on each other, can compute, then checks them; see there.
- `total`: a sum that is not computable while a term is missing.
- `NotComputable`: raised by a relation whose inputs allow no value.
- `quantities_of`: the quantities the relations of a section connect.

An input that is `None` makes a relation not computable: Python raises a `TypeError`
for `None * ...`, which is caught, so relations need no checks for missing values.
"""

from typing import TYPE_CHECKING

from nomad_material_processing.utils import RTOL

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

__all__ = [
    'NotComputable',
    'derive_values',
    'populated',
    'quantities_of',
    'relation',
    'total',
]


# Writing relations


class NotComputable(Exception):
    """Raised by a relation whose inputs allow no value."""


def relation(*quantities: str, group: str | None = None):
    """
    Marks a method of a section as a relation between the named quantities, optionally
    in a `group`, so that `derive_values` can apply relations of one group only.
    """

    def mark(method):
        method.quantities = quantities
        method.group = group
        return method

    return mark


def total(values):
    """The sum of `values`; not computable if a value is missing or there is none."""
    values = list(values)
    if not values or any(value is None for value in values):
        raise TypeError('A value of the sum is missing.')
    return sum(values[1:], values[0])


# Inspecting sections


def populated(section) -> set[str]:
    """
    Names of the quantities and subsections of `section` that have a value now,
    including their aliases.

    Quantities that only have their default, quantities that NOMAD computes on access
    (`Quantity(derived=...)`) and empty subsection lists do not count. Used to keep
    entered values apart from derived ones:

    - `entered = populated(self)` as the first statement of `normalize()`, before
      `super().normalize()` and before writing any value, then
      `derive_values(self, entered, logger)`. What is populated later was derived:
      `populated(self) - entered`.
    - `self.m_cache['entered'] = entered` keeps the set for code that runs later, e.g.
      to copy only entered values. `m_cache` is not saved; a deep copy keeps it.

    Entered values are what the raw file contains. The new NOMAD GUI writes only user
    edits into it; the classic GUI also writes derived values back, which then count
    as entered.
    """
    quantities = {
        name
        for quantity in section.m_def.all_quantities.values()
        if quantity.derived is None and section.m_is_set(quantity)
        for name in [quantity.name, *quantity.aliases]
    }
    sub_sections = {
        name
        for name, sub_section in section.m_def.all_sub_sections.items()
        if section.m_sub_section_count(sub_section) > 0
    }
    return quantities | sub_sections


def _relations_of(section, group: str | None = None) -> list:
    """The relations of the class of `section` and its bases, of `group` if given."""
    found = {}
    for cls in reversed(type(section).__mro__):
        for name, attribute in vars(cls).items():
            if callable(attribute) and hasattr(attribute, 'quantities'):
                found[name] = attribute
    return [method for method in found.values() if group in {None, method.group}]


def quantities_of(section, group: str | None = None) -> set[str]:
    """The quantities connected by the relations of `section`, of `group` if given."""
    return {
        name for method in _relations_of(section, group) for name in method.quantities
    }


# Applying relations


def _solve(section, method, solve_for):
    """The value of `solve_for` from relation `method`, `None` if not computable."""
    try:
        value = method(section, solve_for)
    except (TypeError, ZeroDivisionError, NotComputable):
        return None
    if value is None:
        raise ValueError(f'Relation {method.__name__} cannot solve for "{solve_for}".')
    return value


def _fill_one(section, method) -> bool:
    """Sets the first empty quantity of `method` it can compute; whether it did."""
    for name in method.quantities:
        if getattr(section, name) is None:
            value = _solve(section, method, name)
            if value is not None:
                setattr(section, name, value)
                return True
    return False


def _difference(section, method) -> float:
    """
    How far the relation `method` is from holding, relative to the value it gives for
    its first quantity; 0 unless all its quantities have a value.
    """
    if any(getattr(section, name) is None for name in method.quantities):
        return 0.0
    name = method.quantities[0]
    value, expected = getattr(section, name), _solve(section, method, name)
    if expected is None or value == expected:
        return 0.0
    if expected == 0:
        return float('inf')
    ratio = value / expected
    if hasattr(ratio, 'to'):
        ratio = ratio.to('').magnitude
    return abs(ratio - 1)


def _derive_values_of_section(section, entered, logger, group) -> bool:
    """`derive_values` for one section, in one go."""
    methods = _relations_of(section, group)

    while any(_fill_one(section, method) for method in methods):
        pass

    conflicts = [
        (method, difference)
        for method in methods
        if (difference := _difference(section, method)) > RTOL
    ]
    if not conflicts:
        return True

    quantities = quantities_of(section, group)
    for name in quantities - entered:
        setattr(section, name, None)
    if logger:
        label = getattr(section, 'name', None) or section.m_def.name
        equations = ', '.join(
            f'{method.__doc__ or method.__name__} is off by {difference * 100:.2g} %'
            for method, difference in conflicts
        )
        values = ', '.join(
            f'{name}={getattr(section, name)}' for name in sorted(entered & quantities)
        )
        logger.warning(
            f'The entered values of "{label}" do not agree exactly '
            f'({equations}): {values}. No values were derived.'
        )
    return False


def derive_values(
    sections,
    entered,
    logger: 'BoundLogger' = None,
    group: str | None = None,
) -> bool:
    """
    Applies the relations (of `group`, if given) of one section and its set of
    entered names, or of a list of sections and a list of such sets, e.g. the
    components of a solution, whose mole fractions read each other's amounts:

    1. Sets every empty quantity that a relation can compute, until none can be set.
       A quantity that has a value is never changed.
    2. Checks each relation whose quantities all have a value, with the relative
       tolerance `RTOL`. If one does not hold, every quantity of the section's
       relations that is not in its entered set is unset, and one warning per section
       names the equations and their relative differences.

    Returns:
        bool: Whether all relations hold.
    """
    if hasattr(sections, 'm_def'):
        sections, entered = [sections], [entered]

    def known():
        return [populated(section) for section in sections]

    # A value derived in one section can be the input of another, so pass over all
    # of them until none gains a value; log only in a last pass, so once.
    before = None
    while before != known():
        before = known()
        for section, entered_values in zip(sections, entered):
            _derive_values_of_section(section, entered_values, None, group)
    return all(
        [
            _derive_values_of_section(section, entered_values, logger, group)
            for section, entered_values in zip(sections, entered)
        ]
    )
