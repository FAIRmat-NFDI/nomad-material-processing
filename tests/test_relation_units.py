import pytest
from nomad.metainfo import MSection, Quantity
from structlog import get_logger
from structlog.testing import capture_logs

from nomad_material_processing.relations import derive_values, populated, relation


class SaltInWater(MSection):
    """Masses in different units, and a fraction without unit."""

    salt_mass = Quantity(type=float, unit='g')
    water_mass = Quantity(type=float, unit='kg')
    salt_per_water = Quantity(type=float)

    @relation
    def r1(self, solve_for):
        """salt_per_water = salt_mass / water_mass"""
        match solve_for:
            case SaltInWater.salt_per_water:
                return self.salt_mass / self.water_mass


def test_a_ratio_with_units_is_derived_as_a_plain_number():
    # 2 g of salt in 1 kg of water: 2 g/kg is 0.002.
    sample = SaltInWater(salt_mass=2.0, water_mass=1.0)

    derive_values(sample, populated(sample))

    assert sample.salt_per_water == pytest.approx(0.002)


def test_an_entered_plain_number_agrees_with_a_ratio_with_units():
    sample = SaltInWater(salt_mass=2.0, water_mass=1.0, salt_per_water=0.002)
    with capture_logs() as logs:
        derive_values(
            sample, populated(sample), get_logger(), log_events=['disagreement']
        )

    assert logs == []
