import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import Solution, SolutionComponent


def water_and_ethanol():
    """500 mL of water, and 7.89 g of ethanol (0.789 g/mL), i.e. 10 mL."""
    return Solution(
        name='Water and ethanol',
        components=[
            SolutionComponent(substance_name='Water', volume=500 * ureg('mL')),
            SolutionComponent(
                substance_name='Ethanol',
                mass=7.89 * ureg('g'),
                density=0.789 * ureg('g/mL'),
            ),
        ],
    )


def normalized(solution):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = solution
    normalize_all(archive)
    return archive.data


def test_a_volume_derived_from_mass_and_density_counts_in_calculated_volume(
    mock_pubchem,
):
    solution = normalized(water_and_ethanol())

    assert solution.calculated_volume.to('mL').magnitude == pytest.approx(510)


def test_a_saved_calculated_volume_follows_a_changed_component_volume(mock_pubchem):
    # Saved with 500 mL of water, which was then changed to 250 mL.
    solution = water_and_ethanol()
    solution.calculated_volume = 510 * ureg('mL')
    solution.components[0].volume = 250 * ureg('mL')

    solution = normalized(solution)

    assert solution.calculated_volume.to('mL').magnitude == pytest.approx(260)
