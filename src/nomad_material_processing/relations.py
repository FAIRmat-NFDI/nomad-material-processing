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
Relations between the quantities of a section, such as m = ρ · V, and how
`normalize` uses them to fill in missing values.

A relation is a method of the section, marked with `@relation` and the quantities the
equation connects. It returns the value of the quantity `solve_for`:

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

`@relation(..., group='in solution')` puts a relation into a group. `derive_values`
with a `group` applies only the relations of that group, without one all of them. This
lets relations that need values computed later, for example by a parent section, be
applied at that point.

A value whose inputs are not all known yet cannot be computed (Python raises a
`TypeError` for `None * ...`). A relation raises `NotComputable` if its inputs allow
no value, e.g. a fraction of 1 or more where a part of a total is computed.

`derive_values(section, entered, logger)` in `normalize` applies the relations:

- It sets a quantity only if it is empty and a relation can compute it. Entered values
  are never overwritten.
- It then checks every relation whose values are all known. If one does not hold
  within `RTOL`, the entered values do not agree: every value it derived is unset
  again and a warning gives the difference, so that the user can tell measurement
  scatter from a wrong value. Entered values are never changed.
"""

from typing import TYPE_CHECKING

from nomad_material_processing.utils import RTOL, populated

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger


class NotComputable(Exception):
    """Raised by a relation whose inputs allow no value."""


def relation(*quantities: str, group: str | None = None):
    """
    Marks a method of a section as a relation between the named quantities, optionally
    in a `group`.
    """

    def mark(method):
        method.quantities = quantities
        method.group = group
        return method

    return mark


def total(values):
    """
    The sum of `values`. Like any other value with a missing input, it cannot be
    computed (`TypeError`) if a value is missing or there is none.
    """
    values = list(values)
    if not values or any(value is None for value in values):
        raise TypeError('A value of the sum is missing.')
    return sum(values[1:], values[0])


def relations_of(section, group: str | None = None) -> list:
    """
    The relations defined in the class of `section` and its base classes, only those
    of `group` if given.
    """
    found = {}
    for cls in reversed(type(section).__mro__):
        for name, attribute in vars(cls).items():
            if hasattr(attribute, 'quantities') and callable(attribute):
                found[name] = attribute
    return [method for method in found.values() if group in {None, method.group}]


def quantities_of(section, group: str | None = None) -> set[str]:
    """The quantities connected by the relations of `section`, see `relations_of`."""
    return {
        name for method in relations_of(section, group) for name in method.quantities
    }


def solve(section, method, solve_for):
    """The value of `solve_for` from `method`, or `None` if it cannot be computed."""
    try:
        value = method(section, solve_for)
    except (TypeError, ZeroDivisionError, NotComputable):
        return None
    if value is None:
        raise ValueError(f'Relation {method.__name__} cannot solve for "{solve_for}".')
    return value


def relative_difference(value, expected) -> float:
    """|value / expected - 1|, as a plain number."""
    ratio = value / expected
    if hasattr(ratio, 'to'):
        ratio = ratio.to('').magnitude
    return abs(ratio - 1)


def apply(section, method, report=None) -> bool:
    """
    Sets the first empty quantity of `method` that it can compute, and returns whether
    it did. If all quantities are known and `report` is given, checks the relation
    instead and calls `report(method, difference)` if it does not hold.
    """
    empty = [name for name in method.quantities if getattr(section, name) is None]
    for name in empty:
        value = solve(section, method, name)
        if value is not None:
            setattr(section, name, value)
            return True
    if report and not empty:
        name = method.quantities[0]
        value = solve(section, method, name)
        if value is not None:
            difference = relative_difference(getattr(section, name), value)
            if difference > RTOL:
                report(method, difference)
    return False


def derive_values(
    section,
    entered: set[str],
    logger: 'BoundLogger' = None,
    group: str | None = None,
) -> bool:
    """
    Fills in the empty quantities of `section` that its relations (of `group`, if
    given) can compute, until
    nothing changes. Then checks all relations once. If the entered values do not
    agree, every derived value is unset again and a warning is logged.

    Returns:
        bool: Whether the entered values are consistent.
    """
    methods = relations_of(section, group)

    def run(report=None):
        return [apply(section, method, report) for method in methods]

    while any(run()):
        pass

    conflicts = []
    run(lambda method, difference: conflicts.append((method, difference)))
    if not conflicts:
        return True

    quantities = quantities_of(section, group)
    for name in quantities - entered:
        setattr(section, name, None)
    if logger:
        equations = ', '.join(
            f'{method.__doc__} is off by {difference * 100:.2g} %'
            for method, difference in conflicts
        )
        values = ', '.join(
            f'{name}={getattr(section, name)}' for name in sorted(entered & quantities)
        )
        logger.warning(
            f'The entered values of "{section.name}" do not agree exactly '
            f'({equations}): {values}. No values were derived.'
        )
    return False


def derive_values_together(
    sections: list,
    entered: list[set[str]],
    logger: 'BoundLogger' = None,
    group: str | None = None,
) -> None:
    """
    `derive_values` for sections whose relations depend on each other's values, such
    as fractions of a total: passes over all sections until none gains a value, then a
    last pass that reports values that do not agree, once. `entered[i]` belongs to
    `sections[i]`.
    """

    def known():
        return [populated(section) for section in sections]

    before = None
    while before != known():
        before = known()
        for section, entered_values in zip(sections, entered):
            derive_values(section, entered_values, group=group)
    for section, entered_values in zip(sections, entered):
        derive_values(section, entered_values, logger, group)
