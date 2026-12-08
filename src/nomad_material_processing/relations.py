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
Relations: equations between the quantities of a section, written once in the schema,
from which `normalize` fills in the quantities that are missing.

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
            derive_values(self, entered, logger, log_events=['disagreement'])

An input that is `None` makes a relation not computable: Python raises a `TypeError`
for `None * ...`, which `derive_values` catches, so relations need no checks for
missing values.

The file reads from top to bottom:

1. Writing relations: `relation`, `NotComputable`.
2. Inspecting sections: `populated`, `quantities_of`.
3. Applying relations: `derive_values`, then its steps in the order they run.
4. Helpers used by the steps.
"""

from typing import TYPE_CHECKING

from nomad_material_processing.utils import RTOL

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

__all__ = [
    'LOG_EVENTS',
    'NotComputable',
    'derive_values',
    'populated',
    'quantities_of',
    'relation',
]


# 1. Writing relations


def relation(*quantities: str, group: str | None = None, rtol: float = RTOL):
    """
    Marks a method of a section as a relation between the named quantities.

    - `group`: lets `derive_values` apply the relations of one group only.
    - `rtol`: the relative difference up to which values agree with the relation. The
      default only allows rounding; a relation between values that are measured
      independently, e.g. m = ρ · V with a weighed mass, a pipetted volume and a
      density from the literature, needs the precision of those measurements.
    """

    def mark(method):
        method.quantities = quantities
        method.group = group
        method.rtol = rtol
        return method

    return mark


class NotComputable(Exception):
    """Raised by a relation whose inputs allow no value, e.g. a fraction above 1."""


# 2. Inspecting sections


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
    # For each quantity that has a value of its own (not computed on access), add its
    # name and all its aliases, e.g. `volume` for `measured_volume`, so that a check
    # like `'volume' in entered` holds whichever name the schema or the user uses.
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


def quantities_of(section, group: str | None = None) -> set[str]:
    """The quantities connected by the relations of `section`, of `group` if given."""
    return {
        name for method in _relations_of(section, group) for name in method.quantities
    }


# 3. Applying relations

# The events `derive_values` can log, with their levels.
LOG_EVENTS = {
    # Values do not agree; the derived ones are unset.
    'disagreement': 'warning',
    # Values agree within the tolerance of a relation, but not up to rounding.
    'deviation': 'info',
    # A relation filled in an empty quantity.
    'derived': 'info',
    # A quantity stays empty because the inputs of its relations are missing.
    'not_derived': 'info',
}


def derive_values(
    sections,
    entered,
    logger: 'BoundLogger' = None,
    group: str | None = None,
    log_events=(),
) -> None:
    """
    Applies the relations (of `group`, if given) of one section and its set of
    entered names, or of a list of sections and a list of such sets, e.g. the
    components of a solution, whose mole fractions read each other's amounts:

    1. Sets every empty quantity that a relation can compute, until none can be set.
       A quantity that has a value is never changed.
    2. Checks each relation whose quantities all have a value, with the tolerance
       `rtol` of the relation. If one does not hold, every quantity of the section's
       relations that is not in its entered set is unset.

    Nothing is logged unless the events are named in `log_events` and a `logger` is
    given; see `LOG_EVENTS`. A disagreement is reported in one message per section:
    if two relations give a quantity different values, it names both values and
    relations; otherwise the equation that does not hold.
    """
    unknown = set(log_events) - set(LOG_EVENTS)
    if unknown:
        raise ValueError(f'Unknown log events {sorted(unknown)}; see LOG_EVENTS.')
    if hasattr(sections, 'm_def'):
        sections, entered = [sections], [entered]
    pairs = list(zip(sections, entered))

    def total_population_state():
        return [populated(section) for section in sections]

    # A value derived in one section can be the input of another, so pass over all
    # sections until none gains a value. The messages of these passes are dropped: one
    # can be premature, e.g. "not derived" for a value that the next pass derives.
    before = None
    while before != total_population_state():
        before = total_population_state()
        for section, entered_values in pairs:
            _derive_values_of_section(section, entered_values, group)

    # A last pass adds nothing; its messages describe the final state.
    for section, entered_values in pairs:
        messages = _derive_values_of_section(section, entered_values, group)
        for event, message in messages.items():
            if logger is not None and event in log_events:
                getattr(logger, LOG_EVENTS[event])(message)


def _derive_values_of_section(section, entered, group) -> dict[str, str]:
    """
    One pass of `derive_values` over one section. Returns what there is to report:
    one message per event of `LOG_EVENTS`. Nothing is remembered between passes:
    what has a value now and is not in `entered` was derived.
    """
    methods = _relations_of(section, group)
    label = getattr(section, 'name', None) or section.m_def.name

    # Step 1: fill in what the relations can compute. Filling one quantity can make
    # another relation computable, so repeat until no relation fills anything.
    while any(_fill_one(section, method) for method in methods):
        pass

    # Step 2: check the relations whose quantities all have a value. A difference
    # beyond the tolerance of the relation is a disagreement; a smaller one, e.g.
    # measurement scatter, is accepted.
    deviations = [
        (method, deviation)
        for method in methods
        if (deviation := _deviation(section, method, methods, entered))
    ]
    disagreements = [
        description
        for method, (difference, description) in deviations
        if difference > method.rtol
    ]
    accepted = [
        description
        for method, (difference, description) in deviations
        if difference <= method.rtol
    ]

    # Step 3a: if any does not hold, keep only the entered values.
    if disagreements:
        quantities = quantities_of(section, group)
        for name in quantities - entered:
            setattr(section, name, None)
        values = ', '.join(
            f'{name}={_format(getattr(section, name))}'
            for name in sorted(entered & quantities)
        )
        return {
            'disagreement': f'The entered values of "{label}" do not agree: '
            f'{"; ".join(disagreements)}. Entered: {values}. No values were derived.'
        }

    # Step 3b: otherwise report the accepted differences, what was derived and what
    # could not be.
    messages = {}
    if accepted:
        messages['deviation'] = (
            f'Values of "{label}" differ within the tolerance of their relations: '
            f'{"; ".join(accepted)}.'
        )
    if derived := _derived(section, methods, entered):
        messages['derived'] = f'Derived values of "{label}": {", ".join(derived)}.'
    if not_derived := _not_derived(section, methods):
        messages['not_derived'] = (
            f'Values of "{label}" that cannot be derived: {", ".join(not_derived)}.'
        )
    return messages


# Step 1: filling in


def _fill_one(section, method) -> bool:
    """Sets the first empty quantity of `method` it can compute; whether it did."""
    for name in method.quantities:
        if getattr(section, name) is None:
            value = _ask_for_value_completion_from_relation(section, method, name)
            if value is not None:
                setattr(section, name, value)
                return True
    return False


# Step 2: checking


def _deviation(section, method, methods, entered) -> tuple[float, str] | None:
    """
    How far the relation `method` is from holding: the relative difference and a
    description for messages. `None` if it holds up to rounding (`RTOL`) or a
    quantity of it is empty.
    """
    if any(getattr(section, name) is None for name in method.quantities):
        return None

    # Which quantity to compare: if another relation derived one of the quantities,
    # the two relations give it different values, and the message names both. Else
    # the first quantity stands for the equation.
    others = [other for other in methods if other is not method]
    from_other_relation = [
        (name, source)
        for name in method.quantities
        if name not in entered and (source := _source(section, name, others))
    ]
    name, source = (
        from_other_relation[0] if from_other_relation else (method.quantities[0], None)
    )

    value, expected = getattr(section, name), _ask_for_value_completion_from_relation(section, method, name)
    if expected is None:
        return None
    if hasattr(value, 'units') and hasattr(expected, 'units'):
        # The same unit as the value, so that the message compares like with like.
        expected = expected.to(value.units)
    difference = _relative_difference(value, expected)
    if difference <= RTOL:
        return None

    off_by = f'off by {difference * 100:.2g} %, tolerance {method.rtol * 100:.2g} %'
    if source:
        description = (
            f'{name} is {_format(value)} from {_equation(source)} but '
            f'{_format(expected)} from {_equation(method)} ({off_by})'
        )
    else:
        description = f'{_equation(method)} is {off_by}'
    return difference, description


def _relative_difference(value, expected) -> float:
    if value == expected:
        return 0.0
    if expected == 0:
        return float('inf')
    # `float` also turns a pint ratio with units such as g/kg into a plain number.
    return abs(float(value / expected) - 1)


# Step 3: reporting


def _derived(section, methods, entered) -> list[str]:
    """Each value of the relations that is set but was not entered, and its relation."""
    quantities = {name for method in methods for name in method.quantities}
    descriptions = []
    for name in sorted((populated(section) - entered) & quantities):
        source = _source(section, name, methods)
        equation = f' ({_equation(source)})' if source else ''
        descriptions.append(f'{name} = {_format(getattr(section, name))}{equation}')
    return descriptions


def _not_derived(section, methods) -> list[str]:
    """For each empty quantity, the relations that could give it and what they need."""
    descriptions = []
    for name in sorted({name for method in methods for name in method.quantities}):
        if getattr(section, name) is not None:
            continue
        reasons = []
        for method in methods:
            if name not in method.quantities:
                continue
            needs = [
                other
                for other in method.quantities
                if other != name and getattr(section, other) is None
            ]
            # No missing input, but no value: the relation raised `NotComputable`
            # or divided by zero.
            reasons.append(
                f'{_equation(method)} needs {", ".join(needs)}'
                if needs
                else f'{_equation(method)} has no value for these inputs'
            )
        descriptions.append(f'{name} ({"; ".join(reasons)})')
    return descriptions


# 4. Helpers


def _relations_of(section, group: str | None = None) -> list:
    """The relations of the class of `section` and its bases, of `group` if given."""
    found = {}
    # From the base classes to the class itself, so that a subclass can replace a
    # relation of its base by defining a method of the same name, or switch it off
    # with a method of the same name that is not a relation.
    for cls in reversed(type(section).__mro__):
        for name, attribute in vars(cls).items():
            if callable(attribute) and hasattr(attribute, 'quantities'):
                found[name] = attribute
            else:
                found.pop(name, None)
    return [method for method in found.values() if group in {None, method.group}]


def _ask_for_value_completion_from_relation(section, method, solve_for):
    """The value of `solve_for` from relation `method`, `None` if not computable."""
    try:
        value = method(section, solve_for)
    except (TypeError, ZeroDivisionError, NotComputable):
        return None
    if value is None:
        # The relation has no `case` for this quantity: an error in the schema.
        raise ValueError(f'Relation {method.__name__} cannot solve for "{solve_for}".')
    return value


def _source(section, name, methods):
    """
    The first of the relations `methods` that gives the value `name` has, up to
    rounding, or `None`: the relation it was derived from, found again instead of
    being remembered.
    """
    value = getattr(section, name)
    for method in methods:
        if name in method.quantities:
            expected = _ask_for_value_completion_from_relation(section, method, name)
            if expected is not None and _relative_difference(value, expected) <= RTOL:
                return method
    return None


def _equation(method) -> str:
    """The equation of a relation, from its docstring, for messages."""
    return method.__doc__ or method.__name__


def _format(value) -> str:
    """A value for a message, with a unit prefix that suits its size: 1.2 ml."""
    return f'{value.to_compact():.4g~P}' if hasattr(value, 'units') else f'{value:.4g}'
