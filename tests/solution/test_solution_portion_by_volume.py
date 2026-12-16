import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import (
    Solution,
    SolutionComponent,
    SolutionPortion,
)


def normalized(data):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = data
    normalize_all(archive)
    return archive.data


def test_a_pipetted_portion_needs_only_the_volume_of_the_stock(mock_pubchem):
    # The water was pipetted without a density, so the stock has no mass: only its
    # measured volume gives the part used.
    stock = normalized(
        Solution(
            name='Salt water',
            measured_volume=500 * ureg('mL'),
            components=[
                SolutionComponent(substance_name='Water', volume=500 * ureg('mL')),
                SolutionComponent(
                    substance_name='Sodium Chloride',
                    mass=10 * ureg('g'),
                    component_role='Solute',
                ),
            ],
        )
    )
    # 100 mL of the stock, made up with water to 200 mL.
    result = normalized(
        Solution(
            measured_volume=200 * ureg('mL'),
            components=[
                SolutionPortion(system=stock, volume=100 * ureg('mL')),
                SolutionComponent(substance_name='Water', volume=100 * ureg('mL')),
            ],
        )
    )

    portion = result.components[0]
    assert portion.fraction_used == pytest.approx(0.2)
    water, salt = portion.contents
    assert water.volume.to('mL').magnitude == pytest.approx(100)
    assert salt.mass.to('g').magnitude == pytest.approx(2)
    expected = 2 * ureg('g') / (58.44 * ureg('g/mol')) / (200 * ureg('mL'))
    assert salt.molarity.to('mol/L').magnitude == pytest.approx(
        expected.to('mol/L').magnitude, rel=1e-3
    )
