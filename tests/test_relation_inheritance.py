import pytest
from nomad.metainfo import MSection, Quantity
from structlog import get_logger
from structlog.testing import capture_logs

from nomad_material_processing.relations import derive_values, populated, relation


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


def test_a_relation_sets_a_quantity_the_class_inherits():
    plate = LabelledPlate(area=6.0, height=2.0)

    derive_values(plate, {'area', 'height'})

    assert plate.width.to('m').magnitude == pytest.approx(3.0)


def test_a_class_name_label_matches_a_quantity_redefined_in_a_subclass():
    plate = PlateInCentimetres(area=6.0, height=2.0)

    derive_values(plate, {'area', 'height'})

    assert plate.width.to('cm').magnitude == pytest.approx(300.0)


def test_a_redefined_quantity_is_checked_against_the_relation():
    # 100 cm · 2 m is 2 m², not the entered 6 m².
    plate = PlateInCentimetres(area=6.0, width=100.0, height=2.0)
    with capture_logs() as logs:
        derive_values(
            plate, populated(plate), get_logger(), log_events=['disagreement']
        )

    assert len(logs) == 1
    assert 'do not agree' in logs[0]['event']
