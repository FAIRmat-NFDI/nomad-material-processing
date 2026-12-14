import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import (
    Solution,
    SolutionComponent,
    SolutionComponentReference,
)


def normalized(solution):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = solution
    normalize_all(archive)
    return archive.data


def water_and_salt(water, salt, **solution):
    return Solution(
        components=[
            SolutionComponent(substance_name='Water', mass=water),
            SolutionComponent(
                substance_name='Sodium Chloride', mass=salt, component_role='Solute'
            ),
        ],
        **solution,
    )


def atomic_fractions(solution):
    return {c.element: c.atomic_fraction for c in solution.elemental_composition}


@pytest.mark.parametrize(
    'part_used',
    [
        {'volume': 100 * ureg('mL')},
        {'mass': 102 * ureg('g')},
        {'fraction_used': 0.2},
    ],
    ids=['by volume', 'by mass', 'by fraction used'],
)
def test_a_part_of_a_stock_solution_counts_with_the_elements_of_that_part(
    mock_pubchem, part_used
):
    # A fifth of 500 g water with 10 g salt, plus 100 g water: 200 g water, 2 g salt.
    stock = normalized(
        water_and_salt(
            500 * ureg('g'),
            10 * ureg('g'),
            name='Salt water',
            measured_volume=500 * ureg('mL'),
        )
    )
    from_stock = normalized(
        Solution(
            components=[
                SolutionComponentReference(system=stock, **part_used),
                SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
            ],
        )
    )
    mixed_directly = normalized(water_and_salt(200 * ureg('g'), 2 * ureg('g')))

    expected = atomic_fractions(mixed_directly)
    assert set(expected) == {'H', 'O', 'Na', 'Cl'}
    assert atomic_fractions(from_stock) == pytest.approx(expected)
