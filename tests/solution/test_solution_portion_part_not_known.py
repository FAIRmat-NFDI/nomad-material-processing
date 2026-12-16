from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import (
    Solution,
    SolutionComponent,
    SolutionPortion,
)


def normalized_with_logs(data):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = data
    with capture_logs() as logs:
        normalize_all(archive)
    return archive.data, logs


def test_no_sums_while_the_part_used_of_a_portion_is_not_known(mock_pubchem):
    salt_water, _ = normalized_with_logs(
        Solution(
            name='Salt water',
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
    # 100 g of water and some of the salt water, whose amount was not noted: the
    # fractions of the water and the solvent volume would leave out the salt water.
    result, logs = normalized_with_logs(
        Solution(
            components=[
                SolutionComponent(
                    substance_name='Water',
                    mass=100 * ureg('g'),
                    volume=100 * ureg('mL'),
                ),
                SolutionPortion(system=salt_water),
            ],
        )
    )

    water = result.components[0]
    assert water.mass_fraction is None
    assert water.mole_fraction is None
    assert result.solvent_volume is None
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert any("The part used of 'Salt water' is not known" in w for w in warnings)
