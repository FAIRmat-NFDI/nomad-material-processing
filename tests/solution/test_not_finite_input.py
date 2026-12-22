"""
Nothing is derived from a value that is not a finite number, and it is reported.
"""

import math

from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import Solution, SolutionComponent

EMPTY_ENTRY = 'tests/data/test_solution.archive.yaml'


def test_infinite_molar_mass_gives_no_amount_and_a_warning():
    # 1 g / ∞ g/mol would be 0 mol, which looks like a valid amount.
    archive = parse(EMPTY_ENTRY)[0]
    archive.data = Solution(
        name='Infinite molar mass',
        components=[
            SolutionComponent(
                name='Test solvent',
                mass=1 * ureg('g'),
                molar_mass=math.inf * ureg('g/mol'),
            )
        ],
    )

    with capture_logs() as logs:
        normalize_all(archive)

    assert archive.data.components[0].amount_of_substance is None
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert any('not finite numbers: molar_mass' in warning for warning in warnings)
