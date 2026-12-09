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


def test_a_stock_solution_stays_a_component_and_lists_its_contributions(
    mock_pubchem,
):
    salt_water = normalized(
        Solution(
            name='Salt water',
            measured_volume=500 * ureg('mL'),
            components=[
                SolutionComponent(substance_name='Water', mass=500 * ureg('g')),
                SolutionComponent(
                    substance_name='Sodium Chloride',
                    mass=10 * ureg('g'),
                    component_role='Solute',
                ),
            ],
        )
    )

    # A fifth of the salt water (100 g of water, 2 g of salt) and 100 g of water.
    result = normalized(
        Solution(
            measured_volume=200 * ureg('mL'),
            components=[
                SolutionComponentReference(system=salt_water, volume=100 * ureg('mL')),
                SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
            ],
        )
    )

    stock, _ = result.components
    water_share, salt_share = stock.substances
    assert water_share.mass.to('g').magnitude == pytest.approx(100)
    assert salt_share.mass.to('g').magnitude == pytest.approx(2)
    assert salt_share.mass_fraction == pytest.approx(2 / 202)
    # The resulting water sums both contributions: 200 g of 202 g.
    assert result.solvents[0].mass_fraction == pytest.approx(200 / 202)
