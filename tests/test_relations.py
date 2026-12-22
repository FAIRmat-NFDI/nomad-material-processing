"""
Tests of the relation library, on small sections unrelated to solutions:

1. Missing values are derived.
2. Values that agree within the tolerance of a relation are accepted.
3. Values that disagree are kept, with a warning; what was derived from the others
   is unset, also in other sections.
4. The relation with the narrowest tolerance fills a quantity first (single fill).
5. What is logged, including the switch to multi-fill.
6. Relations that are written wrongly are rejected.
7. Subclasses inherit, replace and switch off relations as Python does methods;
   a quantity of the same name leaves the relation as it is.
"""

import math

import pytest
from nomad.metainfo import MEnum, MSection, Quantity, SubSection
from nomad.units import ureg
from structlog import get_logger
from structlog.testing import capture_logs

from nomad_material_processing import relations
from nomad_material_processing.relations import (
    NotApplicable,
    derive_values,
    populated,
    relation,
)

# Sections


class Rectangle(MSection):
    width = Quantity(type=float, unit='m')
    height = Quantity(type=float, unit='m')
    area = Quantity(type=float, unit='m**2')
    perimeter = Quantity(type=float, unit='m')

    # Lengths measured with a ruler: A = w · h holds within 1 %.
    @relation(rtol=1e-2)
    def r1(self, solve_for):
        """A = w · h"""
        match solve_for:
            case Rectangle.area:
                return self.width * self.height
            case Rectangle.width:
                return self.area / self.height
            case Rectangle.height:
                return self.area / self.width

    @relation
    def r2(self, solve_for):
        """P = 2 · (w + h)"""
        match solve_for:
            case Rectangle.perimeter:
                return 2 * (self.width + self.height)
            case Rectangle.width:
                return self.perimeter / 2 - self.height
            case Rectangle.height:
                return self.perimeter / 2 - self.width


class Square(MSection):
    side = Quantity(type=float, unit='m')
    area = Quantity(type=float, unit='m**2')

    # One label in each of the two accepted forms.
    @relation
    def r1(self, solve_for):
        """A = s²"""
        match solve_for:
            case Square.area:
                return self.side**2
            case self.__class__.side:
                return self.area**0.5


class RoundedSquare(Square):
    """Replaces the relation of its base and calls it with super()."""

    corner_radius = Quantity(type=float, unit='m')

    @relation
    def r1(self, solve_for):
        """A = s² - (4 - π) · r²"""
        match solve_for:
            case Square.area:
                return super().r1(solve_for) - (4 - math.pi) * self.corner_radius**2


class SquareWithoutRelation(Square):
    """Defines r1 without @relation: a plain method, which replaces the relation."""

    def r1(self, solve_for):
        return self.side**2


class SquareWithQuantityR1(Square):
    """A quantity named r1, e.g. from an uploaded schema, leaves the relation."""

    r1 = Quantity(type=float)


class RoundedSquareWithoutRelation(SquareWithoutRelation, RoundedSquare):
    """Two bases define r1: the first one in the method resolution order wins."""


class Plate(MSection):
    width = Quantity(type=float, unit='m')
    height = Quantity(type=float, unit='m')


class LabelledPlate(Plate):
    """Adds the area, and a relation that also sets the width and height it inherits."""

    area = Quantity(type=float, unit='m**2')

    @relation
    def r1(self, solve_for):
        """A = w · h"""
        match solve_for:
            case LabelledPlate.area:
                return self.width * self.height
            case LabelledPlate.width:
                return self.area / self.height
            case self.__class__.height:
                return self.area / self.width


class PlateInCentimetres(LabelledPlate):
    """Redefines the width in another unit; the relation of its base still applies."""

    width = Quantity(type=float, unit='cm')


class Vessel(MSection):
    shape = Quantity(type=MEnum('cube', 'sphere'))
    size = Quantity(type=float, unit='m', description='Edge length or diameter.')
    volume = Quantity(type=float, unit='m**3')

    # The inner `match` chooses the formula; only `match solve_for` names quantities.
    @relation
    def r1(self, solve_for):
        """V = s³ (cube), V = π/6 · d³ (sphere)"""
        match solve_for:
            case Vessel.volume:
                match self.shape:
                    case 'cube':
                        return self.size**3
                    case 'sphere':
                        return math.pi / 6 * self.size**3


class SaltInWater(MSection):
    """Masses in different units, and a fraction without unit."""

    salt_mass = Quantity(type=float, unit='g')
    water_mass = Quantity(type=float, unit='kg')
    salt_per_water = Quantity(type=float)

    # Only the fraction has a `case`: the masses are read, never set.
    @relation
    def r1(self, solve_for):
        """salt_per_water = salt_mass / water_mass"""
        match solve_for:
            case SaltInWater.salt_per_water:
                return self.salt_mass / self.water_mass


class Weighing(MSection):
    """A sample weighed before and after a test; its mass may not change at all."""

    mass_before = Quantity(type=float, unit='g')
    mass_after = Quantity(type=float, unit='g')
    mass_change = Quantity(type=float, unit='g')

    # The balance reads to 0.1 mg.
    @relation(atol=1e-4 * ureg.g)
    def r1(self, solve_for):
        """Δm = m_after - m_before"""
        match solve_for:
            case self.__class__.mass_change:
                return self.mass_after - self.mass_before
            case self.__class__.mass_after:
                return self.mass_before + self.mass_change
            case self.__class__.mass_before:
                return self.mass_after - self.mass_change


class Sample(MSection):
    """Two ways to get the mass: m = ρ · V within 1 %, and m = n · M within 3 %."""

    mass = Quantity(type=float, unit='g')
    density = Quantity(type=float, unit='g/mL')
    volume = Quantity(type=float, unit='mL')
    amount = Quantity(type=float, unit='mol')
    molar_mass = Quantity(type=float, unit='g/mol')


class NarrowRelationFirst(Sample):
    @relation(rtol=0.01)
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case Sample.mass:
                return self.density * self.volume

    @relation(rtol=0.03)
    def r2(self, solve_for):
        """m = n · M"""
        match solve_for:
            case Sample.mass:
                return self.amount * self.molar_mass


class WideRelationFirst(Sample):
    @relation(rtol=0.03)
    def r2(self, solve_for):
        """m = n · M"""
        match solve_for:
            case Sample.mass:
                return self.amount * self.molar_mass

    @relation(rtol=0.01)
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case Sample.mass:
                return self.density * self.volume


class VolumeFromReading(NarrowRelationFirst):
    """Its volume is derived, so m = ρ · V is not computable at first."""

    reading = Quantity(type=float, unit='mL')
    dead_volume = Quantity(type=float, unit='mL')

    @relation
    def r3(self, solve_for):
        """V = reading - dead volume"""
        match solve_for:
            case Sample.volume:
                return self.reading - self.dead_volume


class BatchSample(MSection):
    """A sample taken from a batch: a share of the batch, weighed or measured."""

    mass = Quantity(type=float, unit='g')
    share = Quantity(type=float)
    volume = Quantity(type=float, unit='mL')
    density = Quantity(type=float, unit='g/mL')
    pieces = Quantity(type=int)
    piece_mass = Quantity(type=float, unit='g')

    @relation
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case BatchSample.mass:
                return self.density * self.volume

    @relation
    def r2(self, solve_for):
        """m = pieces · piece mass"""
        match solve_for:
            case BatchSample.mass:
                return self.pieces * self.piece_mass

    @relation
    def r3(self, solve_for):
        """share = m / m of the batch"""
        match solve_for:
            case BatchSample.share:
                return self.mass / self.m_parent.mass


class Batch(MSection):
    mass = Quantity(type=float, unit='g')
    samples = SubSection(section_def=BatchSample, repeats=True)

    # Wider than the relations of a sample, so that it fills after their masses.
    @relation(rtol=5e-2)
    def r1(self, solve_for):
        """m = m / share of the first sample that has both"""
        match solve_for:
            case Batch.mass:
                for sample in self.samples:
                    if sample.mass is not None and sample.share is not None:
                        return sample.mass / sample.share
                raise NotApplicable


# Helpers

DEFAULT = object()  # stands for "log_events not passed"


def derived(section, log_events=DEFAULT):
    """
    Derives the values of `section`, or of a list of sections, with what was set in
    them as entered.
    """
    if isinstance(section, list):
        entered = [populated(each) for each in section]
    else:
        entered = populated(section)
    options = {} if log_events is DEFAULT else {'log_events': log_events}
    with capture_logs() as logs:
        derive_values(section, entered, get_logger(), **options)
    return logs


def warnings_in(logs):
    return [entry['event'] for entry in logs if entry['log_level'] == 'warning']


# Tests


@pytest.mark.parametrize(
    'section, name, expected',
    [
        (Rectangle(area=6.0, width=2.0), 'height', 3 * ureg.m),
        (Square(side=2.0), 'area', 4 * ureg('m**2')),
        (Square(area=9.0), 'side', 3 * ureg.m),
        (LabelledPlate(area=6.0, height=2.0), 'width', 3 * ureg.m),
        (PlateInCentimetres(area=6.0, height=2.0), 'width', 300 * ureg.cm),
        (Vessel(shape='sphere', size=2.0), 'volume', math.pi / 6 * 8 * ureg('m**3')),
        (SaltInWater(salt_mass=2.0, water_mass=1.0), 'salt_per_water', 0.002),
        (SaltInWater(salt_per_water=0.002, water_mass=1.0), 'salt_mass', None),
        (Rectangle(area=math.inf, width=2.0), 'height', None),
        (Square(side=1e200), 'area', None),
        (Square(area=-4.0), 'side', None),
    ],
    ids=[
        'from another relation input',
        'label <ClassName>.<quantity>',
        'label self.__class__.<quantity>',
        'inherited quantity',
        'quantity redefined in a subclass',
        'formula chosen by an inner match',
        'ratio with units as a plain number',
        'quantity without a case: not set',
        'from an infinite value: not set',
        'overflow: not set',
        'complex result: not set',
    ],
)
def test_missing_values_are_derived(section, name, expected):
    derived(section)

    value = getattr(section, name)
    if expected is None:
        assert value is None
    else:
        expected = ureg.Quantity(expected)
        assert ureg.Quantity(value).to(expected.units).magnitude == pytest.approx(
            expected.magnitude
        )


@pytest.mark.parametrize(
    'section',
    [
        # 6.03 m² is 0.5 % more than 2 m · 3 m, within 1 %.
        Rectangle(area=6.03, width=2.0, height=3.0),
        # 0.05 mg is 100 % of the change, but below the resolution of the balance.
        Weighing(mass_before=1.0, mass_after=1.00005, mass_change=0.0),
        SaltInWater(salt_mass=2.0, water_mass=1.0, salt_per_water=0.002),
    ],
    ids=['within rtol', 'within atol', 'plain number and ratio with units'],
)
def test_values_within_the_tolerance_are_accepted(section):
    logs = derived(section)

    assert warnings_in(logs) == []


@pytest.mark.parametrize(
    'section',
    [
        Rectangle(area=7.0, width=2.0, height=3.0),
        Rectangle(area=1.0, width=0.0, height=3.0),
        # 100 cm · 2 m is 2 m², not 6 m².
        PlateInCentimetres(area=6.0, width=100.0, height=2.0),
    ],
    ids=['A ≠ w · h', 'A ≠ w · h = 0', 'quantity redefined in a subclass'],
)
def test_disagreeing_values_are_kept_with_a_warning(section):
    entered = populated(section)

    logs = derived(section)

    assert populated(section) == entered
    [warning] = warnings_in(logs)
    assert 'do not agree' in warning


def test_value_whose_relation_now_reads_other_inputs_is_unset():
    # Sample A: 10 mL at 1 g/mL give 10 g, but 4 pieces of 3 g give 12 g, so its
    # derived mass is unset. The batch mass of 10 g / 0.1 = 100 g came from it; once
    # A has no mass, the relation would read sample B instead: 30 g / 0.2 = 150 g.
    a = BatchSample(
        volume=10 * ureg('mL'),
        density=1 * ureg('g/mL'),
        pieces=4,
        piece_mass=3 * ureg('g'),
        share=0.1,
    )
    b = BatchSample(mass=30 * ureg('g'), share=0.2)
    batch = Batch(samples=[a, b])

    derived([batch, a, b])

    assert a.mass is None
    assert batch.mass is None


# In all cases ρ · V = 1.000 g and n · M = 1.025 g: within 3 %, not within 1 %.
VOLUME_FROM_READING = dict(
    density=1.0, reading=1.5, dead_volume=0.5, amount=1.025, molar_mass=1.0
)


@pytest.mark.parametrize(
    'sample, multi_fill, expected_mass',
    [
        (
            NarrowRelationFirst(density=1.0, volume=1.0, amount=1.025, molar_mass=1.0),
            False,
            1.0,
        ),
        (
            WideRelationFirst(density=1.0, volume=1.0, amount=1.025, molar_mass=1.0),
            False,
            1.0,
        ),
        (VolumeFromReading(**VOLUME_FROM_READING), False, 1.0),
        # The volume is filled in the same pass as m = n · M: the narrow relation
        # then finds the mass filled, 2.5 % off, and reports a disagreement.
        (VolumeFromReading(**VOLUME_FROM_READING), True, None),
    ],
    ids=[
        'narrow relation defined first',
        'narrow relation defined last',
        'input of the narrow relation derived',
        'input of the narrow relation derived, multi-fill: disagreement',
    ],
)
def test_the_relation_with_the_narrowest_tolerance_fills_first(
    monkeypatch, sample, multi_fill, expected_mass
):
    if multi_fill:
        # Multi-fill whatever the number of derivation options.
        monkeypatch.setattr(relations, 'MULTI_FILL_ABOVE_OPTIONS', 0)

    logs = derived(sample)

    if expected_mass is None:
        assert sample.mass is None
        [warning] = warnings_in(logs)
        assert 'do not agree' in warning
    else:
        assert sample.mass.to('g').magnitude == pytest.approx(expected_mass)
        assert warnings_in(logs) == []


@pytest.mark.parametrize(
    'section, log_events, expected',
    [
        (
            Rectangle(area=7.0, width=2.0, height=3.0),
            DEFAULT,
            [('warning', 'A = w · h is off by 14 %, tolerance 1 %')],
        ),
        (Rectangle(area=7.0, width=2.0, height=3.0), (), []),
        (
            # w = 6 / 3 = 2 m from A = w · h, so P = 10 m, but 12 m are entered.
            Rectangle(area=6.0, height=3.0, perimeter=12.0),
            DEFAULT,
            [('warning', 'P = 2 · (w + h) is off by 17 %')],
        ),
        (
            Rectangle(area=6.0, height=3.0, perimeter=12.0),
            DEFAULT,
            [('warning', 'width = 2 m from A = w · h')],
        ),
        (
            Rectangle(area=6.03, width=2.0, height=3.0),
            ('deviation',),
            [('info', 'A = w · h is off by 0.5 %, tolerance 1 %')],
        ),
        (
            Rectangle(area=6.0, width=2.0),
            ('derived',),
            [('info', 'height = 3 m (A = w · h), perimeter = 10 m (P = 2 · (w + h))')],
        ),
        (
            Rectangle(width=2.0),
            ('not_derived',),
            [('info', 'cannot be derived: area, height, perimeter.')],
        ),
        (
            # NaN cannot be checked, so it causes no disagreement either.
            Rectangle(area=math.nan, width=2.0, height=3.0),
            DEFAULT,
            [('warning', 'not finite numbers: area. No values were derived')],
        ),
        (
            # Two derivation options per square: 502, more than 500.
            [Square(side=1.0) for _ in range(251)],
            DEFAULT,
            [('info', 'filled several per pass (502 derivation options)')],
        ),
    ],
    ids=[
        'disagreement by default',
        'nothing',
        'disagreement through a derived value',
        'derived value named in the warning',
        'deviation',
        'derived',
        'not derived',
        'not finite, by default',
        'multi-fill above 500 derivation options, by default',
    ],
)
def test_log_events(section, log_events, expected):
    logs = derived(section, log_events)

    assert len(logs) == len(expected)
    for entry, (level, text) in zip(logs, expected):
        assert entry['log_level'] == level
        assert text in entry['event']


def a_label_of_another_form():
    class Circle(MSection):
        radius = Quantity(type=float, unit='m')

        @relation
        def r1(self, solve_for):
            match solve_for:
                case 'radius':
                    return 1.0


def no_match_on_solve_for():
    class Cube(MSection):
        side = Quantity(type=float, unit='m')
        volume = Quantity(type=float, unit='m**3')

        @relation
        def r1(self, solve_for):
            if solve_for == Cube.volume:
                return self.side**3
            return None


def a_label_of_another_section():
    class Ingredient(MSection):
        mass = Quantity(type=float, unit='kg')

    class Mixture(MSection):
        mass = Quantity(type=float, unit='kg')
        density = Quantity(type=float, unit='kg/m**3')
        volume = Quantity(type=float, unit='m**3')

        # The mixture has a mass of its own, but the label names the ingredient's.
        @relation
        def r1(self, solve_for):
            """mass of an ingredient = density · volume"""
            match solve_for:
                case Ingredient.mass:
                    return self.density * self.volume

    derive_values(Mixture(density=1000.0, volume=0.001), {'density', 'volume'})


@pytest.mark.parametrize(
    'define_and_use, message',
    [
        (a_label_of_another_form, 'write each case as'),
        (no_match_on_solve_for, 'write a `match solve_for:`'),
        (a_label_of_another_section, 'names Ingredient'),
    ],
    ids=['label of another form', 'no match on solve_for', 'label of another section'],
)
def test_wrongly_written_relations_are_rejected(define_and_use, message):
    with pytest.raises(ValueError, match=message):
        define_and_use()


@pytest.mark.parametrize(
    'section, expected_area',
    [
        # 2 m · 2 m - (4 - π) · (0.5 m)² = 3.785 m²
        (RoundedSquare(side=2.0, corner_radius=0.5), 3.785 * ureg('m**2')),
        (SquareWithoutRelation(side=2.0), None),
        (SquareWithQuantityR1(side=2.0), 4.0 * ureg('m**2')),
        (RoundedSquareWithoutRelation(side=2.0, corner_radius=0.5), None),
    ],
    ids=[
        'replaced by a relation that calls super()',
        'replaced by a plain method',
        'not replaced by a quantity',
        'two bases: the first in the method resolution order',
    ],
)
def test_subclasses_inherit_replace_and_switch_off_relations(section, expected_area):
    derived(section)

    if expected_area is None:
        assert section.area is None
    else:
        assert section.area.to('m**2').magnitude == pytest.approx(
            expected_area.magnitude, rel=1e-3
        )
