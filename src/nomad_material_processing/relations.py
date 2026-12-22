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

A relation is a method of the section, marked with `@relation`. It returns the value
of the quantity `solve_for` and never writes. Its `case` labels name the quantities it
can solve for; only these does `derive_values` fill in:

    class SolutionComponent(...):
        @relation
        def r1(self, solve_for):
            \"\"\"m = ρ · V\"\"\"
            match solve_for:
                case SolutionComponent.mass:
                    return self.density * self.volume
                case SolutionComponent.volume:
                    return self.mass / self.density
                case SolutionComponent.density:
                    return self.mass / self.volume

        def normalize(self, archive, logger):
            entered = populated(self)
            derive_values(self, entered, logger)

An input that is `None` makes a relation not computable: Python raises a `TypeError`
for `None * ...`, which `derive_values` catches, so relations need no checks for
missing values. The same holds for an overflow and for a result that is NaN,
infinite or complex. A relation that reads another section that may be missing,
e.g. the solution a component is in, raises `NotApplicable` without it:
`None.attribute` would raise an `AttributeError`, which is not caught, because a
misspelt name raises it too.

Safety in production:

- No user input is run as code: `ast` only reads the source of relations on import.
  Uploaded (YAML) schemas cannot define methods, so they cannot add relations.
- Names for `getattr` and `setattr` come from the `case` labels, checked against
  the section; user data only supplies values.
- Every loop is bounded (one pass per derivation option at most) and nothing is
  called recursively. Filling one value per pass, the number of relation calls
  grows with the square of the number of options, e.g. of the components of a
  solution; above `MULTI_FILL_ABOVE_OPTIONS` options, `derive_values` fills every
  computable value per pass, which needs fewer passes, but as many in the worst
  case.

The file reads from top to bottom:

1. Writing relations: `relation`, `NotApplicable`.
2. Inspecting sections: `populated`, `derivable_quantities`.
3. Applying relations: `derive_values`, then its steps in the order they run.
4. Helpers used by the steps.
"""

import ast
import inspect
import textwrap
from typing import TYPE_CHECKING

import numpy as np
from nomad.metainfo import Reference

from nomad_material_processing.utils import RTOL

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

__all__ = [
    'DEFAULT_ATOL',
    'DEFAULT_RTOL',
    'LOG_EVENTS',
    'MULTI_FILL_ABOVE_OPTIONS',
    'NotApplicable',
    'derive_values',
    'populated',
    'derivable_quantities',
    'relation',
]


# 1. Writing relations

# Default tolerances of a relation. Relations connect values that are often measured
# independently, e.g. m = ρ · V with a weighed mass, a pipetted volume and a density
# from the literature, which agree only within the precision of these measurements.
DEFAULT_RTOL = 2.5e-2
DEFAULT_ATOL = None


def relation(
    method=None,
    *,
    group: str | None = None,
    rtol: float = DEFAULT_RTOL,
    atol=DEFAULT_ATOL,
):
    """
    Marks a method of a section as a relation between the quantities in its `case`
    labels. Used as `@relation`, or as `@relation(group=..., rtol=..., atol=...)`.

    - `group`: lets `derive_values` apply the relations of one group only.
    - `rtol`: the relative difference up to which values agree with the relation: how
      exact the relation is. Relations with a smaller `rtol` fill a quantity first.
    - `atol`: the absolute difference up to which values agree, whatever their size,
      in the unit of the first quantity in the `case` labels, e.g. `1e-6 * ureg.mol`.
      Only for a quantity that can be zero, where any relative difference is large;
      it does not affect the order.
    """

    def mark(method):
        labels = _case_labels(method)
        method.quantities = tuple(name for _, name in labels)
        method.label_classes = tuple(owner for owner, _ in labels)
        method.group = group
        method.rtol = rtol
        method.atol = atol
        return method

    # Without parentheses, Python passes the method itself.
    return mark(method) if method is not None else mark


class NotApplicable(Exception):
    """
    Raised by a relation that gives no value for a section: it does not apply to it,
    e.g. molality to a solvent, its context is missing, e.g. the solution of a
    component, or its inputs allow no value, e.g. a fraction above 1.
    """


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


def derivable_quantities(section, group: str | None = None) -> set[str]:
    """
    The quantities that the relations of `section` (of `group`, if given) can derive:
    those in their `case` labels. Not all quantities of the section, and not the ones
    the relations only read.
    """
    return {
        name
        for relation in _relations_of(section, group)
        for name in relation.quantities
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
    # An entered value is NaN or infinite: nothing is derived from it.
    'not_finite': 'warning',
    # More derivation options than `MULTI_FILL_ABOVE_OPTIONS`: values were multi-filled.
    'multi_fill': 'info',
}

# Above this number of derivation options (a relation and one quantity of its `case`
# labels; 25 per solution component), `derive_values` fills every computable value
# per pass instead of one: one pass per step of the longest chain of derivations
# instead of one per filled value (80 components: 1 s instead of 28 s; the same in
# the worst case). It differs only if a narrow relation becomes computable during a
# pass: a wider one later in the pass may fill its quantity first, and the check may
# then report a disagreement. 0: always, `math.inf`: never.
MULTI_FILL_ABOVE_OPTIONS = 500


def derive_values(
    sections,
    entered,
    logger: 'BoundLogger' = None,
    group: str | None = None,
    log_events=('disagreement', 'not_finite', 'multi_fill'),
) -> None:
    """
    Applies the relations (of `group`, if given) of one section and its set of
    entered names, or of a list of sections and a list of such sets, e.g. the
    components of a solution, whose mole fractions read each other's amounts:

    1. Sets every empty quantity that a relation can compute, until none can be set,
       relations of smaller `rtol` first. A quantity that has a value is never
       changed.
       - Single fill (up to `MULTI_FILL_ABOVE_OPTIONS` options): one quantity per
         pass, always with the relation of smallest `rtol` that can compute one.
       - Multi-fill (above): every quantity that can be computed per pass, in order
         of `rtol`, so one pass per step of the longest chain of derivations. A
         narrow relation whose inputs are filled during a pass may then find its
         quantity filled by a wider one, which can report a disagreement that a
         single fill would not.
    2. Checks each relation whose quantities all have a value: it holds if the
       difference is within its `atol` or the relative difference within its `rtol`.
       If one does not hold, or a value of the section is not a finite number,
       every quantity of the section's relations that is not in its entered set is
       unset, and so is every derived value, also in another section, whose
       relation can no longer compute it or now gives another value, e.g. the mass
       of a solution summed from a component mass that was unset. A derived value
       thus always follows from entered values through relations that hold.

    The events named in `log_events` are logged if a `logger` is given; see
    `LOG_EVENTS`. By default disagreements and non-finite values, which are why
    derived values stay empty, and the use of multi-fill. A disagreement is
    reported in one message per section, naming the equations that do not hold and
    the values other relations derived for them.
    """
    unknown = set(log_events) - set(LOG_EVENTS)
    if unknown:
        raise ValueError(f'Unknown log events {sorted(unknown)}; see LOG_EVENTS.')
    if hasattr(sections, 'm_def'):
        sections, entered = [sections], [entered]
    section_relations = [_relations_of(section, group) for section in sections]
    # The relation that set each derived value, by section and quantity name, in the
    # order of filling (a dict keeps the order of insertion). Written in step 1 only;
    # a value recorded here that is empty later was unset in step 2.
    derivation_history = {}

    # Step 1: fill in every empty quantity that a relation can compute. A filled value
    # can make another relation computable, also in another section.

    derivation_options = [
        (section, relation, name)
        for section, relations in zip(sections, section_relations)
        for relation in relations
        for name in relation.quantities
    ]

    # Narrower tolerances first: a value from a relation with a wide tolerance can be
    # off by more than a narrow one allows, which would then report a disagreement.
    # The sort is stable, so relations with the same `rtol` keep their order.
    derivation_options.sort(key=lambda option: option[1].rtol)
    multi_fill = len(derivation_options) > MULTI_FILL_ABOVE_OPTIONS
    # Each pass fills at least one quantity, which stays filled, so there are never
    # more passes than options.
    for _ in range(len(derivation_options)):
        if not _fill_computable(derivation_options, multi_fill, derivation_history):
            break
    if multi_fill and logger is not None and 'multi_fill' in log_events:
        logger.info(
            f'Values of "{_label(sections[0])}" were filled several per pass '
            f'({len(derivation_options)} derivation options): a relation with a '
            'narrower tolerance may not have filled first. If values are reported to '
            "disagree, check them against each relation's tolerance."
        )

    # Step 2: per section, check the relations, report, and keep only the entered
    # values if one does not hold. The messages come first: they name derived values.
    for section, relations, entered_values in zip(sections, section_relations, entered):
        deviations = {
            relation: deviation
            for relation in relations
            if (deviation := _deviation(section, relation)) is not None
        }
        not_finite = _not_finite_quantities(section)
        # Built before the reset below, because the messages name derived values.
        messages = _log_messages(
            section, relations, deviations, derivation_history, entered_values
        )
        if not_finite or any(
            deviation > relation.rtol for relation, deviation in deviations.items()
        ):
            # Its entered values disagree or are not finite numbers, e.g. 1 g / ∞ g/mol
            # gives 0 mol, so any of its derived values may be wrong.
            for name in derivable_quantities(section, group) - entered_values:
                setattr(section, name, None)
            _unset_values_no_longer_derivable(derivation_history)
        for event, message in messages.items():
            if logger is not None and event in log_events:
                # Each event is logged at the level given in LOG_EVENTS.
                getattr(logger, LOG_EVENTS[event])(message)


def _fill_computable(derivation_options, multi_fill: bool, derivation_history) -> bool:
    """
    Fills the empty quantities whose relation can compute them, in the order of the
    options, and records the relation in `derivation_history`. Without `multi_fill`
    only the first one, so that the next pass starts again with the narrowest
    relation. False if no option can.
    """
    filled = False
    for section, relation, name in derivation_options:
        if getattr(section, name) is not None:
            continue  # only fill in empty quantities
        value = _try_derivation_of_value_from_relation(section, relation, name)
        if value is not None:
            setattr(section, name, value)
            derivation_history[section, name] = relation
            if not multi_fill:
                return True
            filled = True
    return filled


def _deviation(section, relation) -> float | None:
    """
    How far `relation` is from holding: the difference between its first quantity and
    the value the relation gives for it, relative to the larger of the two, so that it
    does not matter which one is entered. A difference up to `atol` counts as none.
    `None` while one of its quantities is empty or the relation gives no value.
    """
    if any(getattr(section, name) is None for name in relation.quantities):
        return None
    name = relation.quantities[0]
    value = getattr(section, name)
    expected = _try_derivation_of_value_from_relation(section, relation, name)
    if expected is None or not _is_finite(value):
        return None
    if value == expected:
        return 0.0
    difference = abs(value - expected)
    if relation.atol is not None and difference <= relation.atol:
        return 0.0
    # At most 2, for values of opposite sign. `float` also turns a pint ratio with
    # units such as g/kg into a plain number.
    return float(difference / max(abs(value), abs(expected)))


def _log_messages(
    section, relations, deviations, derivation_history, entered
) -> dict[str, str]:
    """The messages about one section, by event of `LOG_EVENTS`."""
    label = _label(section)

    def described(relation) -> str:
        """How far `relation` is off, with the values other relations derived for it."""
        text = (
            f'{_equation(relation)} is off by {deviations[relation] * 100:.2g} %, '
            f'tolerance {relation.rtol * 100:.2g} %'
        )
        from_others = [
            f'{name} = {_format(getattr(section, name))} from {_equation(source)}'
            for name in relation.quantities
            if (source := derivation_history.get((section, name)))
            not in {None, relation}
        ]
        return f'{text} ({", ".join(from_others)})' if from_others else text

    messages = {}
    if not_finite := _not_finite_quantities(section):
        messages['not_finite'] = (
            f'Values of "{label}" that are not finite numbers: '
            f'{", ".join(sorted(not_finite))}. No values were derived from them.'
        )

    if disagreeing := [
        relation
        for relation, deviation in deviations.items()
        if deviation > relation.rtol
    ]:
        quantities = {name for relation in disagreeing for name in relation.quantities}
        values = ', '.join(
            f'{name}={_format(getattr(section, name))}'
            for name in sorted(entered & quantities)
        )
        messages['disagreement'] = (
            f'The entered values of "{label}" do not agree: '
            f'{"; ".join(map(described, disagreeing))}. Entered: {values}. '
            'No values were derived.'
        )
        return messages

    if deviating := [
        relation for relation, deviation in deviations.items() if deviation > RTOL
    ]:
        messages['deviation'] = (
            f'Values of "{label}" differ within the tolerance of their relations: '
            f'{"; ".join(map(described, deviating))}.'
        )
    # Without the values unset since step 1, when another section disagreed.
    if derived_names := sorted(
        name
        for each_section, name in derivation_history
        if each_section is section and getattr(section, name) is not None
    ):
        derived = ', '.join(
            f'{name} = {_format(getattr(section, name))} '
            f'({_equation(derivation_history[section, name])})'
            for name in derived_names
        )
        messages['derived'] = f'Derived values of "{label}": {derived}.'
    if missing := {
        name
        for relation in relations
        for name in relation.quantities
        if getattr(section, name) is None
    }:
        messages['not_derived'] = (
            f'Values of "{label}" that cannot be derived: {", ".join(sorted(missing))}.'
        )
    return messages


# 4. Helpers
def _unset_values_no_longer_derivable(derivation_history) -> None:
    """
    Unsets every derived value whose relation, the one that set it, can no longer
    compute it or now gives another value, e.g. the mass of a solution summed from a
    component mass that was unset.
    """
    # One pass in the order of filling is enough: a value was computed from values
    # filled before it, so its inputs are already unset or kept when it is reached.
    for (section, name), relation in derivation_history.items():
        value = getattr(section, name)
        if value is None:
            continue  # never kept or unset earlier
        again = _try_derivation_of_value_from_relation(section, relation, name)
        # Inputs were only unset since, so a relation gives the same value again,
        # unless it reads other inputs when some are missing, e.g. "the first
        # solvent with a volume and a fraction".
        if again is None or _computed_from_other_inputs(value, again):
            setattr(section, name, None)


def _try_derivation_of_value_from_relation(section, relation, solve_for):
    """The value of `solve_for` from `relation`, `None` if not computable."""
    definition = section.m_def.all_quantities[solve_for]
    try:
        value = relation(section, _SolveFor(definition))
    except (TypeError, ArithmeticError, NotApplicable):
        # ArithmeticError: division by zero or overflow.
        return None
    if value is None:
        # Every quantity asked for has its `case`, so a missing `return` is a bug.
        raise ValueError(
            f'Relation {relation.__name__} returns no value for {solve_for} of '
            f'{section.m_def.name}.'
        )
    if definition.unit is None and hasattr(value, 'units'):
        # A ratio keeps units such as g/kg, which NOMAD would drop without converting:
        # it would store 2 for 0.002. Raises a `DimensionalityError` for a value that
        # is not unitless.
        value = value.to('').magnitude
    if not _is_finite(value):
        return None
    return value


def _not_finite_quantities(section) -> set[str]:
    """
    The names of the quantities of `section` whose value is not a finite number, also
    those that no relation solves for but some read, e.g. a molar mass. Only entered
    values can be non-finite: a relation gives no such value.
    """
    return {
        name
        for name, quantity in section.m_def.all_quantities.items()
        # A reference would load the referenced entry; it is no number anyway.
        if not isinstance(quantity.type, Reference)
        and quantity.derived is None
        and section.m_is_set(quantity)
        and not _is_finite(getattr(section, name))
    }


def _computed_from_other_inputs(value, again) -> bool:
    """
    Whether a value computed again by the same relation differs by more than
    rounding (`RTOL`): the relation then read other inputs than when it filled it.
    """
    if value == again:
        return False
    return float(abs(value - again) / max(abs(value), abs(again))) > RTOL


def _is_finite(value) -> bool:
    """False for NaN, infinity and complex numbers."""
    magnitude = getattr(value, 'magnitude', value)
    try:
        return bool(np.isrealobj(magnitude) and np.all(np.isfinite(magnitude)))
    except TypeError:
        return True  # not a number, e.g. a string


class _SolveFor:
    """
    The quantity a relation solves for, as the subject of its `match`. It equals every
    definition of the same name, so that a label `<ClassName>.<quantity>` also matches
    in a subclass that redefines the quantity, e.g. to change its description. The
    definitions themselves are equal only to themselves.
    """

    def __init__(self, definition):
        self.definition = definition

    def __eq__(self, other):
        return getattr(other, 'name', None) == self.definition.name

    # Equal objects must have equal hashes, which a definition, hashed by identity,
    # cannot share: so not hashable.
    __hash__ = None

    def __repr__(self):
        return f'solve_for {self.definition.name}'


def _case_labels(method) -> tuple[tuple[str, str], ...]:
    """
    The `case` labels of `match solve_for` in `method`, in their order, each as
    (class, quantity name): the quantities the relation solves for. The first one
    stands for the equation when the relation is checked. A label is
    `<ClassName>.<name>` or `self.__class__.<name>`. Other `match` statements in the
    method are not read.
    """
    # The labels are read from the source, because Python evaluates them only when
    # the method runs. `dedent`: a method's source is indented in its class.
    function = ast.parse(textwrap.dedent(inspect.getsource(method))).body[0]
    parameters = [argument.arg for argument in function.args.args]
    if len(parameters) != 2:  # noqa: PLR2004
        raise ValueError(
            f'Relation {method.__name__}: write it as a method `(self, solve_for)`.'
        )
    solve_for = parameters[1]
    cases = [
        case
        for node in ast.walk(function)
        if isinstance(node, ast.Match)
        and isinstance(node.subject, ast.Name)
        and node.subject.id == solve_for
        for case in node.cases
    ]
    if not cases:
        raise ValueError(
            f'Relation {method.__name__}: write a `match {solve_for}:` with a '
            '`case` for each quantity the relation solves for.'
        )
    labels = []
    for case in cases:
        attribute = getattr(case.pattern, 'value', None)
        owner = (
            ast.unparse(attribute.value) if isinstance(attribute, ast.Attribute) else ''
        )
        if not (owner == 'self.__class__' or owner.isidentifier()):
            raise ValueError(
                f'Relation {method.__name__}: write each case as '
                '`case <ClassName>.<quantity>:` or `case self.__class__.<quantity>:`, '
                f'not `{ast.unparse(case.pattern)}`.'
            )
        labels.append((owner, attribute.attr))
    return tuple(labels)


def _relations_of(section, group: str | None = None) -> list:
    """The relations of the class of `section` and its bases, of `group` if given."""
    found = {}
    # From the base classes to the class itself, so that a subclass can replace a
    # relation of its base by defining a method of the same name, or switch it off
    # with a method of the same name that is not a relation. Only functions count: a
    # schema built on a section, e.g. an uploaded one, adds quantities and inner
    # sections with names of its choice, which must neither switch off a relation nor
    # be taken for one.
    for cls in reversed(type(section).__mro__):
        for name, attribute in vars(cls).items():
            if not inspect.isfunction(attribute):
                continue
            if hasattr(attribute, 'quantities'):
                found[name] = attribute
            else:
                found.pop(name, None)
    # A label names a quantity of the section by its class or a base class. A label
    # with another class would still match a quantity of the same name here, e.g.
    # `SolutionComponent.mass` the mass of a solution, so it is rejected.
    own_classes = {cls.__name__ for cls in type(section).__mro__} | {'self.__class__'}
    for relation in found.values():
        if foreign := set(relation.label_classes) - own_classes:
            raise ValueError(
                f'Relation {relation.__name__} of {section.m_def.name} names '
                f'{", ".join(sorted(foreign))} in its `case` labels: a relation sets '
                'only quantities of its own section.'
            )
        if unknown := set(relation.quantities) - set(section.m_def.all_quantities):
            raise ValueError(
                f'Relation {relation.__name__} of {section.m_def.name} solves for '
                f'{", ".join(sorted(unknown))}, which the section does not have.'
            )
    return [relation for relation in found.values() if group in {None, relation.group}]


def _label(section) -> str:
    """The name of a section for messages, or its class."""
    return getattr(section, 'name', None) or section.m_def.name


def _equation(relation) -> str:
    """The equation of a relation, from its docstring, for messages."""
    return relation.__doc__ or relation.__name__


def _format(value) -> str:
    """A value for a message, with a unit prefix that suits its size: 1.2 ml."""
    return f'{value.to_compact():.4g~P}' if hasattr(value, 'units') else f'{value:.4g}'
