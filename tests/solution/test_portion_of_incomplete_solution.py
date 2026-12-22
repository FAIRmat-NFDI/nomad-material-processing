"""
A portion of a solution whose substances are not known, because it contains a portion
whose part used is not known, brings no known substances either, at any depth.
"""

import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import (
    Solution,
    SolutionComponent,
    SolutionPortion,
)

EMPTY_ENTRY = 'tests/data/test_solution.archive.yaml'


def normalized(solution):
    """Normalizes `solution` as NOMAD does after an upload; returns it and warnings."""
    archive = parse(EMPTY_ENTRY)[0]
    archive.data = solution
    with capture_logs() as logs:
        normalize_all(archive)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    return archive.data, warnings


def test_solution_with_a_portion_of_an_incomplete_solution_derives_no_sums():
    stock, _ = normalized(
        Solution(
            name='Stock',
            measured_volume=10 * ureg('mL'),
            components=[
                SolutionComponent(
                    name='Stock solvent',
                    component_role='Solvent',
                    mass=10 * ureg('g'),
                    volume=10 * ureg('mL'),
                )
            ],
        )
    )
    # How much of the stock is used is not entered.
    intermediate, _ = normalized(
        Solution(
            name='Intermediate',
            measured_volume=10 * ureg('mL'),
            components=[SolutionPortion(system=stock)],
        )
    )

    final, warnings = normalized(
        Solution(
            name='Final mixture',
            components=[
                SolutionPortion(system=intermediate, volume=5 * ureg('mL')),
                SolutionComponent(
                    name='Added solvent',
                    component_role='Solvent',
                    mass=1 * ureg('g'),
                    volume=1 * ureg('mL'),
                ),
            ],
        )
    )

    portion, added_solvent = final.components
    # Half of the intermediate is used, but what it contains is not known.
    assert portion.fraction_used == pytest.approx(0.5)
    assert portion.contents == []
    assert final.solvent_volume is None
    assert added_solvent.mass_fraction is None
    assert added_solvent.volume_fraction is None
    assert added_solvent.solvent_volume_fraction is None
    assert any("'Intermediate'" in warning for warning in warnings)
