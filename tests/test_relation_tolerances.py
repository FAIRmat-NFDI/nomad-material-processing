from nomad.metainfo import MSection, Quantity
from nomad.units import ureg
from structlog import get_logger
from structlog.testing import capture_logs

from nomad_material_processing.relations import derive_values, populated, relation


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


def test_a_zero_change_agrees_within_the_absolute_tolerance():
    # Δm = 0 is entered, the masses give 0.00005 g: relatively 100 % off, but below
    # the resolution of the balance.
    weighing = Weighing(mass_before=1.0, mass_after=1.00005, mass_change=0.0)
    with capture_logs() as logs:
        derive_values(
            weighing, populated(weighing), get_logger(), log_events=['disagreement']
        )

    assert logs == []
    assert weighing.mass_change.magnitude == 0.0
