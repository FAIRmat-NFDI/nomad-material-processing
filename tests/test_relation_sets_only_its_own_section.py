import pytest
from nomad.metainfo import MSection, Quantity

from nomad_material_processing.relations import derive_values, relation


class Ingredient(MSection):
    mass = Quantity(type=float, unit='kg')


class Mixture(MSection):
    mass = Quantity(type=float, unit='kg')
    density = Quantity(type=float, unit='kg/m**3')
    volume = Quantity(type=float, unit='m**3')

    # The label names the mass of an ingredient, which a relation of the mixture
    # cannot set, although the mixture has a mass of its own.
    @relation
    def r1(self, solve_for):
        """mass of an ingredient = density · volume"""
        match solve_for:
            case Ingredient.mass:
                return self.density * self.volume


def test_a_relation_that_names_a_quantity_of_another_section_is_rejected():
    mixture = Mixture(density=1000.0, volume=0.001)

    with pytest.raises(ValueError, match='names Ingredient'):
        derive_values(mixture, {'density', 'volume'})

    assert mixture.mass is None
