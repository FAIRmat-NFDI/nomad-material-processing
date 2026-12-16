import pytest
from nomad.metainfo import MSection, Quantity

from nomad_material_processing.relations import derive_values, populated, relation

# Two ways to get the mass of a sample: m = ρ · V, exact to 1 %, and m = n · M, exact
# to 3 %. The entered values give 1.000 g and 1.025 g: within 3 %, not within 1 %.


class Sample(MSection):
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


@pytest.mark.parametrize('section_class', [NarrowRelationFirst, WideRelationFirst])
def test_the_relation_with_the_narrower_tolerance_fills_first(section_class):
    sample = section_class(density=1.0, volume=1.0, amount=1.025, molar_mass=1.0)

    derive_values(sample, populated(sample))

    # From m = ρ · V, whatever the order of definition; m = n · M agrees within 3 %.
    assert sample.mass.to('g').magnitude == pytest.approx(1.0)
