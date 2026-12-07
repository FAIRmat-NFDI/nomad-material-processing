import pytest
from nomad.metainfo import MSection, Quantity
from structlog import get_logger
from structlog.testing import capture_logs

from nomad_material_processing.relations import derive_values, populated, relation


class Rectangle(MSection):
    """A section without `name`, unrelated to solutions."""

    width = Quantity(type=float, unit='m')
    height = Quantity(type=float, unit='m')
    area = Quantity(type=float, unit='m**2')

    @relation('area', 'width', 'height')
    def r1(self, solve_for):
        """A = w · h"""
        match solve_for:
            case 'area':
                return self.width * self.height
            case 'width':
                return self.area / self.height
            case 'height':
                return self.area / self.width


def derived(**entered):
    rectangle = Rectangle(**entered)
    with capture_logs() as logs:
        consistent = derive_values(rectangle, populated(rectangle), get_logger())
    return rectangle, consistent, logs


def test_missing_value_is_derived():
    rectangle, consistent, _ = derived(area=6.0, width=2.0)

    assert consistent
    assert rectangle.height.to('m').magnitude == pytest.approx(3.0)


@pytest.mark.parametrize(
    'entered',
    [
        {'area': 7.0, 'width': 2.0, 'height': 3.0},
        {'area': 1.0, 'width': 0.0, 'height': 3.0},
    ],
    ids=['A ≠ w · h', 'A ≠ w · h = 0'],
)
def test_disagreeing_values_are_kept_with_a_warning(entered):
    rectangle, consistent, logs = derived(**entered)

    assert not consistent
    assert populated(rectangle) == set(entered)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert len(warnings) == 1
    assert 'A = w · h' in warnings[0]
