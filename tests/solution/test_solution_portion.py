"""
Tests of portions of other solutions, and of the example files:

1. The part used of a portion, and what it brings.
2. Values in a solution made with a portion.
3. Nothing is summed while the part used of a portion is not known, also of a
   portion in the solution a portion refers to, or while a portion refers to no
   solution.
4. A portion larger than its solution is kept, with a warning.
5. A portion adds the elements of the part used.
6. The example files give the values stated in their header comments.

Molar masses as in the PubChem mock (conftest.py), e.g. NaCl 58.44, PbI2 461.0 g/mol.
"""

import os

import pytest
import yaml
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import (
    Solution,
    SolutionComponent,
    SolutionPortion,
)

EMPTY_ENTRY = 'tests/data/test_solution.archive.yaml'
EXAMPLES = os.path.join(os.path.dirname(__file__), '..', 'data', 'solution_examples')

# Helpers


def normalized(data):
    """Normalizes `data` as NOMAD does after an upload; returns it and the warnings."""
    archive = parse(EMPTY_ENTRY)[0]
    archive.data = data
    with capture_logs() as logs:
        normalize_all(archive)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    return archive.data, warnings


def assert_value(actual, expected, label=''):
    """`expected` is a number, a quantity with unit, or None for "no value"."""
    if expected is None:
        assert actual is None, label
        return
    expected = ureg.Quantity(expected)
    assert ureg.Quantity(actual).to(expected.units).magnitude == pytest.approx(
        expected.magnitude, rel=1e-3
    ), label


def assert_values(solution, expected):
    """
    `expected`: (where, name, value). `where` is None for the solution, `i` for its
    component i, and `(i, j)` for the content j of the portion i.
    """
    for where, name, value in expected:
        if where is None:
            section = solution
        elif isinstance(where, int):
            section = solution.components[where]
        else:
            section = solution.components[where[0]].contents[where[1]]
        assert_value(getattr(section, name), value, f'{where}: {name}')


def salt_water(water=None, **solution):
    """A stock: 500 g of water and 10 g of sodium chloride, weighed."""
    stock, _ = normalized(
        Solution(
            name='Salt water',
            components=[
                SolutionComponent(
                    substance_name='Water', **(water or {'mass': 500 * ureg('g')})
                ),
                SolutionComponent(
                    substance_name='Sodium Chloride',
                    mass=10 * ureg('g'),
                    component_role='Solute',
                ),
            ],
            **solution,
        )
    )
    return stock


def lead_iodide_in_dmf():
    """A stock: 1 mL of DMF and 1 mmol of lead iodide, 1.1 mL of solution."""
    stock, _ = normalized(
        Solution(
            name='Lead iodide in DMF',
            measured_volume=1.1 * ureg('mL'),
            components=[
                SolutionComponent(
                    substance_name='N,N-Dimethylformamide', volume=1 * ureg('mL')
                ),
                SolutionComponent(
                    substance_name='Lead Iodide',
                    component_role='Solute',
                    amount_of_substance=1 * ureg('mmol'),
                ),
            ],
        )
    )
    return stock


# Test 1: the part used


@pytest.mark.parametrize(
    'stock, portion, expected_fraction_used, expected_salt',
    [
        ({}, {'mass': 102 * ureg('g')}, 0.2, 2 * ureg('g')),
        (
            {'measured_volume': 500 * ureg('mL')},
            {'volume': 100 * ureg('mL')},
            0.2,
            2 * ureg('g'),
        ),
        (
            # Without a density of the water, the stock has no mass: only its volume.
            {
                'water': {'volume': 500 * ureg('mL')},
                'measured_volume': 500 * ureg('mL'),
            },
            {'volume': 100 * ureg('mL')},
            0.2,
            2 * ureg('g'),
        ),
        ({}, {'fraction_used': 1}, 1, 10 * ureg('g')),
        ({}, {'volume': 100 * ureg('mL')}, None, None),
        ({}, {}, None, None),
    ],
    ids=[
        'weighed',
        'pipetted, volume of the stock measured',
        'pipetted, stock without mass',
        'added to in its own vessel',
        'pipetted, volume of the stock not measured',
        'nothing entered',
    ],
)
def test_part_used_of_a_portion(
    mock_pubchem, stock, portion, expected_fraction_used, expected_salt
):
    result, _ = normalized(
        Solution(components=[SolutionPortion(system=salt_water(**stock), **portion)])
    )

    portion = result.components[0]
    assert_value(portion.fraction_used, expected_fraction_used)
    if expected_salt is None:
        assert portion.contents == []
    else:
        _, salt = portion.contents
        assert_value(salt.mass, expected_salt)


# Test 2: values in a solution made with a portion


@pytest.mark.parametrize(
    'solution, expected',
    [
        pytest.param(
            # A fifth of the salt water (100 g water, 2 g salt), diluted to 200 mL.
            lambda: Solution(
                measured_volume=200 * ureg('mL'),
                components=[
                    SolutionPortion(
                        system=salt_water(measured_volume=500 * ureg('mL')),
                        volume=100 * ureg('mL'),
                    ),
                    SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
                ],
            ),
            [
                ((0, 1), 'molarity', 2 / 58.44 / 0.2 * ureg('mol/L')),
                # Each source of water has its own contribution.
                ((0, 0), 'molarity', 100 / 18.015 / 0.2 * ureg('mol/L')),
                (1, 'molarity', 100 / 18.015 / 0.2 * ureg('mol/L')),
            ],
            id='dilution',
        ),
        pytest.param(
            # Half of the stock (0.5 mL DMF) and DMSO at a solvent fraction of 0.5.
            lambda: Solution(
                solvent_volume=1 * ureg('mL'),
                components=[
                    SolutionPortion(
                        system=lead_iodide_in_dmf(), volume=0.55 * ureg('mL')
                    ),
                    SolutionComponent(
                        substance_name='Dimethyl Sulfoxide', solvent_volume_fraction=0.5
                    ),
                ],
            ),
            [
                (1, 'volume', 0.5 * ureg('mL')),
                ((0, 0), 'solvent_volume_fraction', 0.5),
            ],
            id='solvent fraction with a portion and the solvent volume',
        ),
    ],
)
def test_values_in_a_solution_with_a_portion(mock_pubchem, solution, expected):
    # Built in the test: the stock is normalized first, with the mock in place.
    result, _ = normalized(solution())

    assert_values(result, expected)


# Test 3: the part used not known


def test_no_sums_while_the_part_used_of_a_portion_is_not_known(mock_pubchem):
    # 100 g of water and some salt water, whose amount was not noted: the fractions
    # of the water and the solvent volume would leave out the salt water.
    result, warnings = normalized(
        Solution(
            components=[
                SolutionComponent(
                    substance_name='Water',
                    mass=100 * ureg('g'),
                    volume=100 * ureg('mL'),
                ),
                SolutionPortion(system=salt_water()),
            ],
        )
    )

    water = result.components[0]
    assert water.mass_fraction is None
    assert water.mole_fraction is None
    assert result.solvent_volume is None
    assert any("The part used of 'Salt water' is not known" in w for w in warnings)


def test_no_sums_while_a_portion_in_the_referenced_solution_is_not_known(
    mock_pubchem,
):
    # Half of the intermediate is used, but how much salt water went into it was not
    # noted, so what the half contains is not known either.
    intermediate, _ = normalized(
        Solution(
            name='Intermediate',
            measured_volume=10 * ureg('mL'),
            components=[SolutionPortion(system=salt_water())],
        )
    )

    result, warnings = normalized(
        Solution(
            components=[
                SolutionPortion(system=intermediate, volume=5 * ureg('mL')),
                SolutionComponent(
                    substance_name='Water', mass=1 * ureg('g'), volume=1 * ureg('mL')
                ),
            ],
        )
    )

    portion, water = result.components
    assert portion.fraction_used == pytest.approx(0.5)
    assert water.mass_fraction is None
    assert water.volume_fraction is None
    assert result.solvent_volume is None
    assert any("The substances of 'Intermediate'" in w for w in warnings)


def test_no_sums_from_saved_contents_of_a_portion_without_a_solution(mock_pubchem):
    # The classic GUI saves the derived contents of a portion. Here the reference to
    # the salt water was removed afterwards, so these contents are out of date.
    result, warnings = normalized(
        Solution(
            components=[
                SolutionComponent(
                    substance_name='Water',
                    mass=100 * ureg('g'),
                    volume=100 * ureg('mL'),
                ),
                SolutionPortion(
                    name='Salt water',
                    fraction_used=0.1,
                    contents=[
                        SolutionComponent(substance_name='Water', mass=50 * ureg('g')),
                    ],
                ),
            ],
        )
    )

    water, portion = result.components
    assert portion.contents == []
    assert water.mass_fraction is None
    assert result.mass is None
    assert any("'Salt water' refers to no solution" in w for w in warnings)


# Test 4: a portion larger than its solution


def test_portion_larger_than_its_solution_is_kept_with_a_warning(mock_pubchem):
    stock = salt_water(measured_volume=500 * ureg('mL'))

    result, warnings = normalized(
        Solution(components=[SolutionPortion(system=stock, volume=600 * ureg('mL'))])
    )

    assert_value(result.components[0].volume, 600 * ureg('mL'))
    assert any('than the solution contains' in warning for warning in warnings)


# Test 5: elements


def atomic_fractions(solution):
    return {c.element: c.atomic_fraction for c in solution.elemental_composition}


@pytest.mark.parametrize(
    'part_used',
    [
        {'volume': 100 * ureg('mL')},
        {'mass': 102 * ureg('g')},
        {'fraction_used': 0.2},
    ],
    ids=['by volume', 'by mass', 'by fraction used'],
)
def test_a_portion_adds_the_elements_of_the_part_used(mock_pubchem, part_used):
    # A fifth of 500 g water with 10 g salt, plus 100 g water: 200 g water, 2 g salt.
    stock = salt_water(measured_volume=500 * ureg('mL'))
    from_stock, _ = normalized(
        Solution(
            components=[
                SolutionPortion(system=stock, **part_used),
                SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
            ],
        )
    )
    mixed_directly, _ = normalized(
        Solution(
            components=[
                SolutionComponent(substance_name='Water', mass=200 * ureg('g')),
                SolutionComponent(
                    substance_name='Sodium Chloride',
                    mass=2 * ureg('g'),
                    component_role='Solute',
                ),
            ],
        )
    )

    expected = atomic_fractions(mixed_directly)
    assert set(expected) == {'H', 'O', 'Na', 'Cl'}
    assert atomic_fractions(from_stock) == pytest.approx(expected)


# Test 6: the example files


def processed_example(file_name):
    """
    Processes an example file. A reference to another entry resolves only within an
    upload, so a referenced example file is processed and set in its place; the
    file names it by its path from the root of the upload, the folder included.
    """
    with open(os.path.join(EXAMPLES, file_name)) as file:
        raw = yaml.safe_load(file)['data']
    stocks = {}
    for index, component in enumerate(raw.get('components', [])):
        reference = component.pop('system', None)
        if reference is not None:
            path = reference.split('/mainfile/')[1].removesuffix('#data')
            folder, stock_file = path.split('/')
            assert folder == 'solution_examples', reference
            stocks[index] = processed_example(stock_file)
    solution = Solution.m_from_dict(raw)
    for index, stock in stocks.items():
        solution.components[index].system = stock
    result, _ = normalized(solution)
    return result


@pytest.mark.parametrize(
    'file_name, expected',
    [
        (
            'salt_water_stock.archive.yaml',
            [
                (None, 'mass', 510 * ureg('g')),
                (None, 'density', 1.02 * ureg('g/mL')),
                (0, 'volume', 500 * ureg('mL')),
                (1, 'molarity', 10 / 58.44 / 0.5 * ureg('mol/L')),
                (1, 'mass_fraction', 10 / 510),
            ],
        ),
        (
            'lead_iodide_in_dmf.archive.yaml',
            [
                (1, 'amount_of_substance', 10 * ureg('mmol')),
                (1, 'mass', 4.61 * ureg('g')),
                (0, 'mass', 9.44 * ureg('g')),
                (None, 'mass', 14.05 * ureg('g')),
                (None, 'density', 1.405 * ureg('g/mL')),
            ],
        ),
        (
            # 0.5 mol/L in 0.25 L: 125 mmol, 7.305 g.
            'salt_water_by_concentration.archive.yaml',
            [
                (1, 'amount_of_substance', 125 * ureg('mmol')),
                (1, 'mass', 7.305 * ureg('g')),
                (None, 'mass', 257.305 * ureg('g')),
                (1, 'mass_fraction', 7.305 / 257.305),
            ],
        ),
        (
            # 2 mmol per 1.888 g and per 2 mL of DMF; no measured volume.
            'lead_iodide_by_amount.archive.yaml',
            [
                (1, 'mass', 0.922 * ureg('g')),
                (None, 'mass', 2.81 * ureg('g')),
                (1, 'molality', 2 / 1.888 * ureg('mol/kg')),
                (1, 'amount_per_solvent_volume', 1.0 * ureg('mol/L')),
                (1, 'molarity', None),
                (0, 'molality', None),
                (0, 'amount_per_solvent_volume', None),
            ],
        ),
        (
            # 100 mL of the stock (a fifth) and 100 mL of water.
            'diluted_salt_water.archive.yaml',
            [
                (0, 'mass', 102 * ureg('g')),
                (0, 'fraction_used', 0.2),
                ((0, 0), 'mass', 100 * ureg('g')),
                ((0, 1), 'mass', 2 * ureg('g')),
                ((0, 1), 'mass_fraction', 2 / 202),
                ((0, 0), 'mass_fraction', 100 / 202),
                (1, 'mass_fraction', 100 / 202),
                ((0, 1), 'molarity', 2 / 58.44 / 0.2 * ureg('mol/L')),
                (None, 'calculated_volume', 200 * ureg('mL')),
            ],
        ),
        (
            # 1 mL DMF:DMSO 4:1, 1.2 mol/L per solvent volume, PbI2:MAI 1:1.
            'perovskite_precursor.archive.yaml',
            [
                (0, 'volume', 0.8 * ureg('mL')),
                (1, 'volume', 0.2 * ureg('mL')),
                (2, 'amount_of_substance', 1.2 * ureg('mmol')),
                (3, 'amount_of_substance', 1.2 * ureg('mmol')),
                (3, 'mass', 1.2 * 158.97 * ureg('mg')),
            ],
        ),
        (
            # 10 g of a 2 wt% solution.
            'salt_water_by_mass_fraction.archive.yaml',
            [
                (1, 'mass', 0.2 * ureg('g')),
                (0, 'mass', 9.8 * ureg('g')),
                (1, 'amount_of_substance', 0.2 / 58.44 * ureg('mol')),
            ],
        ),
    ],
    ids=lambda value: (
        value.removesuffix('.archive.yaml') if isinstance(value, str) else ''
    ),
)
def test_example_files(mock_pubchem, file_name, expected):
    assert_values(processed_example(file_name), expected)
