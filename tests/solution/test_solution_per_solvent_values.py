import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import Solution, SolutionComponent


def test_values_per_solvent_are_derived_for_solutes_only(mock_pubchem):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = Solution(
        components=[
            SolutionComponent(
                substance_name='Water',
                mass=500 * ureg('g'),
                density=1.0 * ureg('g/mL'),
            ),
            SolutionComponent(
                substance_name='Sodium Chloride',
                component_role='Solute',
                amount_of_substance=0.1 * ureg('mol'),
            ),
        ],
    )

    normalize_all(archive)

    water, salt = archive.data.components
    # 0.1 mol per 0.5 kg and per 0.5 L of water.
    assert salt.molality.to('mol/kg').magnitude == pytest.approx(0.2)
    assert salt.amount_per_solvent_volume.to('mol/L').magnitude == pytest.approx(0.2)
    assert water.molality is None
    assert water.amount_per_solvent_volume is None
