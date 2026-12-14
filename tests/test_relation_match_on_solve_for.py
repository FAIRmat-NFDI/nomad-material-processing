import math

import pytest
from nomad.metainfo import MEnum, MSection, Quantity

from nomad_material_processing.relations import derive_values, relation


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


def test_a_relation_can_choose_its_formula_with_another_match():
    vessel = Vessel(shape='sphere', size=2.0)

    derive_values(vessel, {'shape', 'size'})

    assert vessel.volume.magnitude == pytest.approx(math.pi / 6 * 8)


def test_a_relation_without_match_on_solve_for_is_rejected():
    with pytest.raises(ValueError, match='write a `match solve_for:`'):

        class Cube(MSection):
            side = Quantity(type=float, unit='m')
            volume = Quantity(type=float, unit='m**3')

            @relation
            def r1(self, solve_for):
                if solve_for == Cube.volume:
                    return self.side**3
                return None
