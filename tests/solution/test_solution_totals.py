import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg

from nomad_material_processing.solution.general import Solution, SolutionComponent


def normalized(solution):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = solution
    normalize_all(archive)
    return archive.data


def test_mass_fraction_from_the_mass_of_the_solution(mock_pubchem):
    # 0.2 g of NaCl in 10 g of solution; the water was not weighed.
    solution = normalized(
        Solution(
            mass=10 * ureg('g'),
            components=[
                SolutionComponent(substance_name='Water'),
                SolutionComponent(
                    substance_name='Sodium Chloride',
                    component_role='Solute',
                    mass=0.2 * ureg('g'),
                ),
            ],
        )
    )

    _, salt = solution.components
    assert salt.mass_fraction == pytest.approx(0.02)


def test_solvent_volume_fraction_from_the_solvent_volume(mock_pubchem):
    # 0.8 mL of DMF in 1 mL of DMF and DMSO; the DMSO was not measured.
    solution = normalized(
        Solution(
            solvent_volume=1 * ureg('mL'),
            components=[
                SolutionComponent(
                    substance_name='N,N-Dimethylformamide', volume=0.8 * ureg('mL')
                ),
                SolutionComponent(substance_name='Dimethyl Sulfoxide'),
            ],
        )
    )

    dmf, _ = solution.components
    assert dmf.solvent_volume_fraction == pytest.approx(0.8)


def test_amount_from_the_concentration_per_solvent_volume(mock_pubchem):
    # 1.2 mol/L of lead iodide in 1 mL of DMF and DMSO, mixed in an unknown ratio.
    solution = normalized(
        Solution(
            solvent_volume=1 * ureg('mL'),
            components=[
                SolutionComponent(substance_name='N,N-Dimethylformamide'),
                SolutionComponent(substance_name='Dimethyl Sulfoxide'),
                SolutionComponent(
                    substance_name='Lead Iodide',
                    component_role='Solute',
                    amount_per_solvent_volume=1.2 * ureg('mol/L'),
                ),
            ],
        )
    )

    *_, lead_iodide = solution.components
    assert lead_iodide.amount_of_substance.to('mmol').magnitude == pytest.approx(1.2)


def test_solvent_volumes_from_one_volume_and_the_ratio(mock_pubchem):
    # 0.8 mL of DMF in DMF:DMSO 4:1; neither the total nor the DMSO was measured.
    solution = normalized(
        Solution(
            components=[
                SolutionComponent(
                    substance_name='N,N-Dimethylformamide',
                    volume=0.8 * ureg('mL'),
                    solvent_volume_fraction=0.8,
                ),
                SolutionComponent(
                    substance_name='Dimethyl Sulfoxide', solvent_volume_fraction=0.2
                ),
            ],
        )
    )

    _, dmso = solution.components
    assert solution.solvent_volume.to('mL').magnitude == pytest.approx(1.0)
    assert dmso.volume.to('mL').magnitude == pytest.approx(0.2)
