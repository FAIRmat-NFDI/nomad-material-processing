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
    perimeter = Quantity(type=float, unit='m')

    # Lengths measured with a ruler: A = w · h holds within 1 %.
    @relation('area', 'width', 'height', rtol=1e-2)
    def r1(self, solve_for):
        """A = w · h"""
        match solve_for:
            case 'area':
                return self.width * self.height
            case 'width':
                return self.area / self.height
            case 'height':
                return self.area / self.width

    @relation('perimeter', 'width', 'height')
    def r2(self, solve_for):
        """P = 2 · (w + h)"""
        match solve_for:
            case 'perimeter':
                return 2 * (self.width + self.height)
            case 'width':
                return self.perimeter / 2 - self.height
            case 'height':
                return self.perimeter / 2 - self.width


def derived(
    log_events=('disagreement', 'deviation', 'derived', 'not_derived'), **entered
):
    rectangle = Rectangle(**entered)
    with capture_logs() as logs:
        derive_values(
            rectangle, populated(rectangle), get_logger(), log_events=log_events
        )
    return rectangle, logs


def messages(logs, level):
    return [entry['event'] for entry in logs if entry['log_level'] == level]


def test_missing_value_is_derived():
    rectangle, _ = derived(area=6.0, width=2.0)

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
    rectangle, logs = derived(**entered)

    assert populated(rectangle) == set(entered)
    warnings = messages(logs, 'warning')
    assert len(warnings) == 1
    assert 'A = w · h' in warnings[0]


def test_values_within_the_tolerance_of_a_relation_are_accepted():
    # 6.03 m² is 0.5 % more than 2 m · 3 m.
    rectangle, logs = derived(area=6.03, width=2.0, height=3.0)

    assert rectangle.perimeter.to('m').magnitude == pytest.approx(10.0)
    assert messages(logs, 'warning') == []
    [info] = [message for message in messages(logs, 'info') if 'tolerance' in message]
    assert 'A = w · h is off by 0.5 %, tolerance 1 %' in info


def test_nothing_is_logged_unless_requested():
    rectangle, logs = derived(log_events=(), area=7.0, width=2.0, height=3.0)

    assert rectangle.perimeter is None
    assert logs == []


def test_two_values_of_one_quantity_are_named_in_the_warning():
    # The width is 6 / 3 = 2 m from A = w · h,
    # but 12 / 2 - 3 = 3 m from P = 2 · (w + h).
    rectangle, logs = derived(area=6.0, height=3.0, perimeter=12.0)

    assert rectangle.width is None
    [warning] = messages(logs, 'warning')
    assert 'width is' in warning
    for text in ['2 m', '3 m', 'A = w · h', 'P = 2 · (w + h)']:
        assert text in warning


def test_derived_values_are_logged_on_request():
    _, logs = derived(area=6.0, width=2.0)

    [info] = messages(logs, 'info')
    assert 'height = 3 m (A = w · h)' in info
    assert 'perimeter = 10 m (P = 2 · (w + h))' in info


def test_values_that_cannot_be_derived_are_logged_on_request():
    _, logs = derived(log_events=('not_derived',), width=2.0)

    [info] = messages(logs, 'info')
    assert 'area (A = w · h needs height)' in info
    assert 'perimeter (P = 2 · (w + h) needs height)' in info
