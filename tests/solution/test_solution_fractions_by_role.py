import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import Solution, SolutionComponent


def test_fractions_among_solvents_and_among_solutes(mock_pubchem):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = Solution(
        components=[
            SolutionComponent(
                substance_name='N,N-Dimethylformamide', volume=4 * ureg('mL')
            ),
            SolutionComponent(
                substance_name='Dimethyl Sulfoxide', volume=1 * ureg('mL')
            ),
            SolutionComponent(
                substance_name='Lead Iodide',
                component_role='Solute',
                amount_of_substance=1.05 * ureg('mmol'),
            ),
            SolutionComponent(
                substance_name='Methylammonium Iodide',
                component_role='Solute',
                amount_of_substance=1.0 * ureg('mmol'),
            ),
        ],
    )

    normalize_all(archive)

    solution = archive.data
    dmf, dmso, lead_iodide, mai = solution.components
    assert solution.solvent_volume.to('mL').magnitude == pytest.approx(5)
    assert dmf.solvent_volume_fraction == pytest.approx(0.8)
    assert dmso.solvent_volume_fraction == pytest.approx(0.2)
    # PbI2:MAI 1.05:1.
    assert lead_iodide.solute_mole_fraction == pytest.approx(1.05 / 2.05)
    assert mai.solute_mole_fraction == pytest.approx(1.0 / 2.05)
    # Each fraction is taken among its own role only.
    assert dmf.solute_mole_fraction is None
    assert lead_iodide.solvent_volume_fraction is None
