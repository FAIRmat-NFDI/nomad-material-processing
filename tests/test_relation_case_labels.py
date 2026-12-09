import pytest
from nomad.metainfo import MSection, Quantity

from nomad_material_processing.relations import derive_values, relation


class Square(MSection):
    """A section without `name`, unrelated to solutions."""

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


class Rectangle(MSection):
    width = Quantity(type=float, unit='m')
    height = Quantity(type=float, unit='m')
    area = Quantity(type=float, unit='m**2')

    # Only the area has a `case`: width and height are read, never set.
    @relation
    def r1(self, solve_for):
        """A = w · h"""
        match solve_for:
            case self.__class__.area:
                return self.width * self.height


@pytest.mark.parametrize(
    'entered, name, expected',
    [({'side': 2.0}, 'area', 4.0), ({'area': 9.0}, 'side', 3.0)],
    ids=['area from side (Square.area)', 'side from area (self.__class__.side)'],
)
def test_both_label_forms_derive_values(entered, name, expected):
    square = Square(**entered)

    derive_values(square, set(entered))

    assert getattr(square, name).magnitude == pytest.approx(expected)


def test_a_quantity_without_a_case_is_not_derived():
    rectangle = Rectangle(area=6.0, width=2.0)

    derive_values(rectangle, {'area', 'width'})

    assert rectangle.height is None


def test_a_label_of_another_form_is_rejected():
    with pytest.raises(ValueError, match='write each case as'):

        class Circle(MSection):
            radius = Quantity(type=float, unit='m')

            @relation
            def r1(self, solve_for):
                match solve_for:
                    case 'radius':
                        return 1.0


def test_a_class_name_label_does_not_match_a_quantity_redefined_in_a_subclass():
    class SquareInCentimetres(Square):
        area = Quantity(type=float, unit='cm**2')

    with pytest.raises(ValueError, match='no case matches area'):
        derive_values(SquareInCentimetres(side=2.0), {'side'})
