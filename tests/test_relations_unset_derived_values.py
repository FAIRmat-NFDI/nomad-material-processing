"""
After values disagree, nothing may stay derived from the values that were unset,
also not through a relation that would now read other inputs.
"""

from nomad.metainfo import MSection, Quantity, SubSection
from nomad.units import ureg

from nomad_material_processing.relations import (
    NotApplicable,
    derive_values,
    populated,
    relation,
)


class Sample(MSection):
    """A sample taken from a batch: a share of the batch, weighed or measured."""

    mass = Quantity(type=float, unit='g')
    share = Quantity(type=float)
    volume = Quantity(type=float, unit='mL')
    density = Quantity(type=float, unit='g/mL')
    pieces = Quantity(type=int)
    piece_mass = Quantity(type=float, unit='g')

    @relation
    def r1(self, solve_for):
        """mass = density · volume"""
        match solve_for:
            case Sample.mass:
                return self.density * self.volume

    @relation
    def r2(self, solve_for):
        """mass = pieces · piece_mass"""
        match solve_for:
            case Sample.mass:
                return self.pieces * self.piece_mass

    @relation
    def r3(self, solve_for):
        """share = mass / mass of the batch"""
        match solve_for:
            case Sample.share:
                return self.mass / self.m_parent.mass


class Batch(MSection):
    mass = Quantity(type=float, unit='g')
    samples = SubSection(section_def=Sample, repeats=True)

    # Wider than the relations of a sample, so that it fills after their masses.
    @relation(rtol=5e-2)
    def r1(self, solve_for):
        """mass = mass / share of the first sample that has both"""
        match solve_for:
            case Batch.mass:
                for sample in self.samples:
                    if sample.mass is not None and sample.share is not None:
                        return sample.mass / sample.share
                raise NotApplicable


def test_value_whose_relation_now_reads_other_inputs_is_unset():
    # Sample A: 10 mL at 1 g/mL give 10 g, but 4 pieces of 3 g give 12 g, so its
    # derived mass is unset. The batch mass of 10 g / 0.1 = 100 g came from it; once
    # A has no mass, the relation would read sample B instead: 30 g / 0.2 = 150 g.
    a = Sample(
        volume=10 * ureg('mL'),
        density=1 * ureg('g/mL'),
        pieces=4,
        piece_mass=3 * ureg('g'),
        share=0.1,
    )
    b = Sample(mass=30 * ureg('g'), share=0.2)
    batch = Batch(samples=[a, b])

    derive_values([batch, a, b], [populated(batch), populated(a), populated(b)])

    assert a.mass is None
    assert batch.mass is None
