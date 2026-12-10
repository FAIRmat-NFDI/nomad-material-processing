import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import Solution, SolutionComponent


def salt_water_saved_by_version_1_0_7(water_density=None):
    """
    500 mL of water without density and 10 g of salt, as version 1.0.7 saved it: the
    water has no mass, so the mass of the solution is only the salt, and the density
    is that mass divided by the volume of the water.
    """
    return Solution(
        name='Salt water',
        mass=10 * ureg('g'),
        density=0.02 * ureg('g/mL'),
        calculated_volume=500 * ureg('mL'),
        components=[
            SolutionComponent(
                substance_name='Water', volume=500 * ureg('mL'), density=water_density
            ),
            SolutionComponent(
                substance_name='Sodium Chloride',
                component_role='Solute',
                mass=10 * ureg('g'),
            ),
        ],
    )


@pytest.mark.parametrize(
    'water_density, expected_mass_in_g',
    [(None, None), (1 * ureg('g/mL'), 510.0)],
    ids=['water without density', 'water density entered later'],
)
def test_a_mass_saved_without_a_component_is_derived_again(
    mock_pubchem, water_density, expected_mass_in_g
):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = salt_water_saved_by_version_1_0_7(water_density)
    with capture_logs() as logs:
        normalize_all(archive)

    solution = archive.data
    if expected_mass_in_g is None:
        assert solution.mass is None
        assert solution.density is None
    else:
        assert solution.mass.to('g').magnitude == pytest.approx(expected_mass_in_g)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert not any('do not agree' in warning for warning in warnings)
