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

A value whose inputs are not all known yet cannot be computed (Python raises a
`TypeError` for `None * ...`).

`derive_values(section, entered, logger)` in `normalize` applies the relations:

- It sets a quantity only if it is empty and a relation can compute it. Entered values
  are never overwritten.
- It then checks every relation whose values are all known. If one does not hold,
  the entered values contradict each other: every value it derived is unset again
  and a warning is logged. Entered values are never changed.
"""

from typing import TYPE_CHECKING

import numpy as np

from nomad_material_processing.utils import RTOL

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger


def relation(*quantities: str):
    """Marks a method of a section as a relation between the named quantities."""

    def mark(method):
        method.quantities = quantities
        return method

    return mark


def relations_of(section) -> list:
    """The relations defined in the class of `section` and its base classes."""
    found = {}
    for cls in reversed(type(section).__mro__):
        for name, attribute in vars(cls).items():
            if hasattr(attribute, 'quantities') and callable(attribute):
                found[name] = attribute
    return list(found.values())


def solve(section, method, solve_for):
    """The value of `solve_for` from `method`, or `None` if it cannot be computed."""
    try:
        value = method(section, solve_for)
    except (TypeError, ZeroDivisionError):
        return None
    if value is None:
        raise ValueError(f'Relation {method.__name__} cannot solve for "{solve_for}".')
    return value


def apply(section, method, report=None) -> bool:
    """
    Sets the first empty quantity of `method` that it can compute, and returns whether
    it did. If all quantities are known and `report` is given, checks the relation
    instead and calls `report(method)` if it does not hold.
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
        if value is not None and not np.isclose(
            getattr(section, name), value, rtol=RTOL, atol=0
        ):
            report(method)
    return False


def derive_values(section, entered: set[str], logger: 'BoundLogger' = None) -> bool:
    """
    Fills in the empty quantities of `section` that its relations can compute, until
    nothing changes. Then checks all relations once. If the entered values contradict
    each other, every derived value is unset again and a warning is logged.

    Returns:
        bool: Whether the entered values are consistent.
    """
    methods = relations_of(section)

    def run(report=None):
        return [apply(section, method, report) for method in methods]

    while any(run()):
        pass

    conflicts = []
    run(conflicts.append)
    if not conflicts:
        return True

    quantities = {name for method in methods for name in method.quantities}
    for name in quantities - entered:
        setattr(section, name, None)
    if logger:
        equations = ', '.join(method.__doc__ for method in conflicts)
        values = ', '.join(
            f'{name}={getattr(section, name)}' for name in sorted(entered & quantities)
        )
        logger.warning(
            f'The entered values of "{section.name}" contradict each other '
            f'({equations}): {values}. No values were derived.'
        )
    return False
