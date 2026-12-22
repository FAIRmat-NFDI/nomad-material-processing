"""
A value that disagrees in one component must not live on in values derived from it
in other sections, e.g. in a total of the solution.
"""

import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import Solution, SolutionComponent

EMPTY_ENTRY = 'tests/data/test_solution.archive.yaml'


def test_solution_total_is_not_derived_from_a_rejected_component_mass():
    # The solvent's entered values give two masses: 1 mL · 0.8 g/mL = 0.8 g and
    # 12 mmol · 80 g/mol = 0.96 g. Its mass is rejected, so the solution has no mass.
    archive = parse(EMPTY_ENTRY)[0]
    archive.data = Solution(
        name='Conflicting component',
        components=[
            SolutionComponent(
                name='Test solvent',
                volume=1 * ureg('mL'),
                density=0.8 * ureg('g/mL'),
                amount_of_substance=12 * ureg('mmol'),
                molar_mass=80 * ureg('g/mol'),
            ),
            SolutionComponent(
                name='Consistent solvent',
                volume=1 * ureg('mL'),
                density=1.0 * ureg('g/mL'),
            ),
        ],
    )

    with capture_logs() as logs:
        normalize_all(archive)

    solution = archive.data
    conflicting, consistent = solution.components
    assert conflicting.mass is None
    assert solution.mass is None
    assert solution.density is None
    # Values that do not depend on the rejected mass are still derived.
    assert consistent.mass.to('g').magnitude == pytest.approx(1.0)
    assert solution.calculated_volume.to('mL').magnitude == pytest.approx(2.0)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert any('"Test solvent" do not agree' in warning for warning in warnings)
