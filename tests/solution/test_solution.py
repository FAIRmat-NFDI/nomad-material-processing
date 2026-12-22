"""
Tests of a solution made from pure components (portions of other solutions: see
test_solution_portion.py):

1. The values of a component.
2. The totals of a solution.
3. Concentrations and fractions, from the amounts and the other way round.
4. Values that disagree, or are not finite numbers, are kept, with a warning.
5. Derived values follow an edit of the entered ones.
6. Normalizing a saved solution again changes nothing.
7. Entries saved by version 1.0.7 or earlier.

Molar masses as in the PubChem mock (conftest.py), e.g. NaCl 58.44, PbI2 461.0 g/mol.
"""

import math

import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.solution.general import (
    MolarConcentration,
    Solution,
    SolutionComponent,
)

EMPTY_ENTRY = 'tests/data/test_solution.archive.yaml'

# Helpers


def normalized(data):
    """
    Normalizes `data`, or the entry in the file named by `data`, as NOMAD does after
    an upload. Returns the data and the warnings logged.
    """
    if isinstance(data, str):
        archive = parse(data)[0]
    else:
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
    """`expected`: (component index, or None for the solution, name, value)."""
    for where, name, value in expected:
        section = solution if where is None else solution.components[where]
        assert_value(getattr(section, name), value, f'{where}: {name}')


def lead_iodide_in_dmf(lead_iodide=None, **solution):
    """1 mL of DMF (0.944 g/mL) and 461 mg (1 mmol) of lead iodide: 1.405 g."""
    if lead_iodide is None:
        lead_iodide = {'mass': 461 * ureg('mg')}
    return Solution(
        name='Lead iodide in DMF',
        components=[
            SolutionComponent(
                substance_name='N,N-Dimethylformamide',
                volume=1 * ureg('mL'),
                density=0.944 * ureg('g/mL'),
            ),
            SolutionComponent(
                substance_name='Lead Iodide', component_role='Solute', **lead_iodide
            ),
        ],
        **solution,
    )


def dmf_dmso_lead_iodide_mai(dmf=None, dmso=None, lead_iodide=None, mai=None, **sol):
    """A perovskite precursor solution: DMF and DMSO, lead iodide and MAI."""
    return Solution(
        components=[
            SolutionComponent(substance_name='N,N-Dimethylformamide', **(dmf or {})),
            SolutionComponent(substance_name='Dimethyl Sulfoxide', **(dmso or {})),
            SolutionComponent(
                substance_name='Lead Iodide',
                component_role='Solute',
                **(lead_iodide or {}),
            ),
            SolutionComponent(
                substance_name='Methylammonium Iodide',
                component_role='Solute',
                **(mai or {}),
            ),
        ],
        **sol,
    )


def water_and_salt(water=None, salt=None, **solution):
    return Solution(
        components=[
            SolutionComponent(substance_name='Water', **(water or {})),
            SolutionComponent(
                substance_name='Sodium Chloride',
                component_role='Solute',
                **(salt or {}),
            ),
        ],
        **solution,
    )


def water_and_ethanol(**solution):
    """500 mL of water, and 7.89 g of ethanol (0.789 g/mL), i.e. 10 mL."""
    return Solution(
        components=[
            SolutionComponent(substance_name='Water', volume=500 * ureg('mL')),
            SolutionComponent(
                substance_name='Ethanol',
                mass=7.89 * ureg('g'),
                density=0.789 * ureg('g/mL'),
            ),
        ],
        **solution,
    )


# Test 1: the values of a component

# 1 mL of a substance X with ρ = 0.8 g/mL and M = 80 g/mol weighs 800 mg and is
# 10 mmol.
X = {
    'mass': 800 * ureg('mg'),
    'volume': 1 * ureg('mL'),
    'density': 0.8 * ureg('g/mL'),
    'amount_of_substance': 10 * ureg('mmol'),
    'molar_mass': 80 * ureg('g/mol'),
}


def x_case(entered, known):
    """X with the `entered` values: afterwards the `known` ones have X's values."""
    return pytest.param(
        {name: X[name] for name in entered},
        {name: X[name] if name in known else None for name in X},
        id='X from ' + ', '.join(sorted(entered)),
    )


ALL = set(X)


@pytest.mark.parametrize('context', ['alone', 'in a solution'])
@pytest.mark.parametrize(
    'entered, expected',
    [
        x_case({'volume', 'density', 'molar_mass'}, ALL),
        x_case({'mass', 'density', 'molar_mass'}, ALL),
        x_case({'mass', 'volume', 'molar_mass'}, ALL),
        x_case({'amount_of_substance', 'density', 'molar_mass'}, ALL),
        x_case({'amount_of_substance', 'volume', 'molar_mass'}, ALL),
        x_case({'mass', 'molar_mass'}, {'mass', 'amount_of_substance', 'molar_mass'}),
        x_case(
            {'amount_of_substance', 'molar_mass'},
            {'mass', 'amount_of_substance', 'molar_mass'},
        ),
        x_case({'volume', 'density'}, {'mass', 'volume', 'density'}),
        x_case({'volume', 'molar_mass'}, {'volume', 'molar_mass'}),
        pytest.param(
            {'substance_name': 'N,N-Dimethylformamide', 'mass': 800 * ureg('mg')},
            {
                'molar_mass': 73.09 * ureg('g/mol'),
                'amount_of_substance': 800 * ureg('mg') / (73.09 * ureg('g/mol')),
            },
            id='molar mass: PubChem molecular weight',
        ),
        pytest.param(
            {
                'substance_name': 'N,N-Dimethylformamide',
                'mass': 800 * ureg('mg'),
                'molar_mass': 80 * ureg('g/mol'),
            },
            {
                'molar_mass': 80 * ureg('g/mol'),
                'amount_of_substance': 10 * ureg('mmol'),
            },
            id='molar mass: entered',
        ),
        pytest.param(
            {
                'substance_name': 'Water Without Molecular Weight',
                'mass': 800 * ureg('mg'),
            },
            {
                'molar_mass': 18.0106 * ureg('g/mol'),
                'amount_of_substance': 800 * ureg('mg') / (18.0106 * ureg('g/mol')),
            },
            id='molar mass: PubChem exact mass',
        ),
        pytest.param(
            # 802.4 mg weighed, 0.3 % more than 0.8 g/mL · 1 mL.
            {**X, 'mass': 802.4 * ureg('mg'), 'amount_of_substance': None},
            {'mass': 802.4 * ureg('mg'), 'amount_of_substance': 10.03 * ureg('mmol')},
            id='measured values within the tolerance',
        ),
    ],
)
def test_values_of_a_component(mock_pubchem, context, entered, expected):
    component = SolutionComponent(name='X', **entered)
    data = component if context == 'alone' else Solution(components=[component])

    result, warnings = normalized(data)

    if context == 'in a solution':
        result = result.components[0]
    assert warnings == []
    for name, value in expected.items():
        assert_value(getattr(result, name), value, name)


# Test 2: the totals of a solution


@pytest.mark.parametrize(
    'solution, expected',
    [
        pytest.param(
            lead_iodide_in_dmf(),
            {
                'mass': 1.405 * ureg('g'),
                'measured_volume': None,
                'density': None,
                # The lead iodide was weighed: no volume before mixing.
                'calculated_volume': None,
            },
            id='components only',
        ),
        pytest.param(
            lead_iodide_in_dmf(density=1.307 * ureg('g/mL')),
            {'mass': 1.405 * ureg('g'), 'measured_volume': 1.075 * ureg('mL')},
            id='density entered',
        ),
        pytest.param(
            lead_iodide_in_dmf(measured_volume=1.075 * ureg('mL')),
            {'mass': 1.405 * ureg('g'), 'density': 1.307 * ureg('g/mL')},
            id='volume entered',
        ),
        pytest.param(
            lead_iodide_in_dmf(lead_iodide={}),
            {'mass': None},
            id='a component without mass',
        ),
        pytest.param(
            water_and_ethanol(),
            {'calculated_volume': 510 * ureg('mL')},
            id='volume before mixing, with a volume from mass and density',
        ),
        pytest.param(
            dmf_dmso_lead_iodide_mai(
                dmf={'volume': 4 * ureg('mL')}, dmso={'volume': 1 * ureg('mL')}
            ),
            {'solvent_volume': 5 * ureg('mL')},
            id='solvent volume',
        ),
    ],
)
def test_totals_of_a_solution(mock_pubchem, solution, expected):
    result, _ = normalized(solution)

    for name, value in expected.items():
        assert_value(getattr(result, name), value, name)


# Test 3: concentrations and fractions, both ways

# Lead iodide in DMF: 1 mmol PbI2 and 12.92 mmol DMF; 0.461 g and 0.944 g; with a
# density of 1.307 g/mL, 1.075 mL of solution.


@pytest.mark.parametrize(
    'solution, expected',
    [
        pytest.param(
            lead_iodide_in_dmf(density=1.307 * ureg('g/mL')),
            [
                (1, 'molarity', 0.930 * ureg('mol/L')),
                (1, 'mass_concentration', 428.8 * ureg('g/L')),
                (1, 'molality', 1.059 * ureg('mol/kg')),
                (1, 'amount_per_solvent_volume', 1.0 * ureg('mol/L')),
                (1, 'mole_fraction', 0.0719),
                (0, 'mole_fraction', 0.9281),
                (1, 'mass_fraction', 0.328),
                (0, 'mass_fraction', 0.672),
                # The lead iodide was weighed: no volume, so no volume fractions.
                (1, 'volume_fraction', None),
                (0, 'volume_fraction', None),
            ],
            id='from amounts, volume of the solution known',
        ),
        pytest.param(
            lead_iodide_in_dmf(),
            [
                (1, 'molarity', None),
                (1, 'mass_concentration', None),
                (1, 'molality', 1.059 * ureg('mol/kg')),
                (1, 'amount_per_solvent_volume', 1.0 * ureg('mol/L')),
                # Values per solvent are defined for solutes only.
                (0, 'molality', None),
            ],
            id='from amounts, volume of the solution not known',
        ),
        pytest.param(
            dmf_dmso_lead_iodide_mai(
                dmf={'volume': 4 * ureg('mL')},
                dmso={'volume': 1 * ureg('mL')},
                lead_iodide={'amount_of_substance': 1.05 * ureg('mmol')},
                mai={'amount_of_substance': 1.0 * ureg('mmol')},
            ),
            [
                (0, 'solvent_volume_fraction', 0.8),
                (1, 'solvent_volume_fraction', 0.2),
                (2, 'solute_mole_fraction', 1.05 / 2.05),
                (3, 'solute_mole_fraction', 1.0 / 2.05),
                # Each fraction is taken among its own role only.
                (0, 'solute_mole_fraction', None),
                (2, 'solvent_volume_fraction', None),
            ],
            id='fractions within one role, from amounts and volumes',
        ),
        pytest.param(
            # 0.2 g of NaCl in 10 g of solution; the water was not weighed.
            water_and_salt(salt={'mass': 0.2 * ureg('g')}, mass=10 * ureg('g')),
            [(1, 'mass_fraction', 0.02)],
            id='mass fraction from the mass of the solution',
        ),
        pytest.param(
            # 0.8 mL of DMF in 1 mL of solvents; the DMSO was not measured.
            dmf_dmso_lead_iodide_mai(
                dmf={'volume': 0.8 * ureg('mL')}, solvent_volume=1 * ureg('mL')
            ),
            [(0, 'solvent_volume_fraction', 0.8)],
            id='solvent fraction from the solvent volume',
        ),
        pytest.param(
            # 12.916 mmol of DMF are 93 %: 12.916 · 0.07 / 0.93 = 0.9721 mmol PbI2.
            lead_iodide_in_dmf(lead_iodide={'mole_fraction': 0.07}),
            [
                (1, 'amount_of_substance', 0.9721 * ureg('mmol')),
                (0, 'mole_fraction', 0.93),
            ],
            id='amount from a mole fraction and the other amounts',
        ),
        pytest.param(
            lead_iodide_in_dmf(lead_iodide={'mole_fraction': 1.2}),
            [(1, 'amount_of_substance', None), (0, 'mole_fraction', None)],
            id='no amount from a fraction above 1',
        ),
        pytest.param(
            lead_iodide_in_dmf(
                lead_iodide={'amount_per_solvent_volume': 1.0 * ureg('mol/L')}
            ),
            [
                (1, 'amount_of_substance', 1.0 * ureg('mmol')),
                (1, 'mass', 461 * ureg('mg')),
                (None, 'mass', 1.405 * ureg('g')),
            ],
            id='amount from the amount per solvent volume',
        ),
        pytest.param(
            lead_iodide_in_dmf(
                lead_iodide={'molarity': 0.930 * ureg('mol/L')},
                measured_volume=1.075 * ureg('mL'),
            ),
            [
                (1, 'amount_of_substance', 1.0 * ureg('mmol')),
                (1, 'mass', 461 * ureg('mg')),
                (None, 'mass', 1.405 * ureg('g')),
            ],
            id='amount from the molarity',
        ),
        pytest.param(
            lead_iodide_in_dmf(
                lead_iodide={
                    'molar_concentration': MolarConcentration(
                        measured_concentration=0.930 * ureg('mol/L')
                    )
                },
                measured_volume=1.075 * ureg('mL'),
            ),
            [(1, 'amount_of_substance', 1.0 * ureg('mmol'))],
            id='amount from a saved measured_concentration',
        ),
        pytest.param(
            # DMF and DMSO mixed in an unknown ratio.
            dmf_dmso_lead_iodide_mai(
                lead_iodide={'amount_per_solvent_volume': 1.2 * ureg('mol/L')},
                solvent_volume=1 * ureg('mL'),
            ),
            [(2, 'amount_of_substance', 1.2 * ureg('mmol'))],
            id='amount from the amount per solvent volume of several solvents',
        ),
        pytest.param(
            # DMF:DMSO 4:1 with 0.8 mL of DMF; neither the total nor DMSO measured.
            dmf_dmso_lead_iodide_mai(
                dmf={'volume': 0.8 * ureg('mL'), 'solvent_volume_fraction': 0.8},
                dmso={'solvent_volume_fraction': 0.2},
            ),
            [
                (None, 'solvent_volume', 1.0 * ureg('mL')),
                (1, 'volume', 0.2 * ureg('mL')),
            ],
            id='solvent volumes from one volume and the ratio',
        ),
    ],
)
def test_concentrations_and_fractions(mock_pubchem, solution, expected):
    result, _ = normalized(solution)

    assert_values(result, expected)


# Test 4: values that disagree


@pytest.mark.parametrize(
    'data, expected',
    [
        pytest.param(
            SolutionComponent(
                name='X',
                mass=900 * ureg('mg'),
                volume=X['volume'],
                density=X['density'],
                molar_mass=X['molar_mass'],
            ),
            {'mass': 900 * ureg('mg'), 'amount_of_substance': None},
            id='m ≠ ρ · V',
        ),
        pytest.param(
            # Without the disagreement, the volume would be 800 mg / 0.8 g/mL.
            SolutionComponent(
                name='X',
                mass=X['mass'],
                density=X['density'],
                amount_of_substance=12 * ureg('mmol'),
                molar_mass=X['molar_mass'],
            ),
            {'amount_of_substance': 12 * ureg('mmol'), 'volume': None},
            id='n ≠ m / M',
        ),
        pytest.param(
            # 1.307 g/mL · 1.2 mL = 1.568 g, but the components weigh 1.405 g.
            lead_iodide_in_dmf(
                measured_volume=1.2 * ureg('mL'), density=1.307 * ureg('g/mL')
            ),
            {
                'mass': None,
                'measured_volume': 1.2 * ureg('mL'),
                'density': 1.307 * ureg('g/mL'),
            },
            id='solution: m ≠ ρ · V',
        ),
        pytest.param(
            # X's mass is rejected as in 'n ≠ m / M', so the solution has no mass
            # summed from it; the volumes of both components still add up.
            Solution(
                components=[
                    SolutionComponent(
                        name='X',
                        volume=X['volume'],
                        density=X['density'],
                        amount_of_substance=12 * ureg('mmol'),
                        molar_mass=X['molar_mass'],
                    ),
                    SolutionComponent(
                        name='Y', volume=1 * ureg('mL'), density=1 * ureg('g/mL')
                    ),
                ]
            ),
            {'mass': None, 'density': None, 'calculated_volume': 2 * ureg('mL')},
            id='solution: no total from a rejected component mass',
        ),
    ],
)
def test_disagreeing_values_are_kept_with_a_warning(mock_pubchem, data, expected):
    result, warnings = normalized(data)

    [warning] = warnings
    assert 'do not agree' in warning
    for name, value in expected.items():
        assert_value(getattr(result, name), value, name)


def test_infinite_molar_mass_gives_no_amount_and_a_warning(mock_pubchem):
    # 1 g / ∞ g/mol would be 0 mol, which looks like a valid amount.
    result, warnings = normalized(
        SolutionComponent(
            name='X', mass=1 * ureg('g'), molar_mass=math.inf * ureg('g/mol')
        )
    )

    assert result.amount_of_substance is None
    assert any('not finite numbers: molar_mass' in w for w in warnings)


# Test 5: derived values follow an edit

DELETE = object()  # stands for "the value is removed from the raw file"


@pytest.mark.parametrize(
    'solution, edit, expected',
    [
        pytest.param(
            lead_iodide_in_dmf(),
            {'volume': 0.002},  # liter
            [(0, 'mass', 1.888 * ureg('g')), (None, 'mass', 2.349 * ureg('g'))],
            id='volume of DMF changed',
        ),
        pytest.param(
            lead_iodide_in_dmf(),
            {'volume': DELETE, 'mass': 0.000944},  # kilogram
            [(0, 'volume', 1 * ureg('mL')), (None, 'mass', 1.405 * ureg('g'))],
            id='DMF given by its mass instead',
        ),
        pytest.param(
            # Saved with the volume before mixing of 500 mL water and 10 mL ethanol.
            water_and_ethanol(calculated_volume=510 * ureg('mL')),
            {'volume': 0.25},  # liter
            [(None, 'calculated_volume', 260 * ureg('mL'))],
            id='volume of water changed, volume before mixing saved',
        ),
    ],
)
def test_derived_values_follow_an_edit(mock_pubchem, solution, edit, expected):
    # The raw file holds what was saved; the edit changes the first component.
    raw = solution.m_to_dict()
    for name, value in edit.items():
        if value is DELETE:
            del raw['components'][0][name]
        else:
            raw['components'][0][name] = value

    result, _ = normalized(Solution.m_from_dict(raw))

    assert_values(result, expected)


# Test 6: normalizing again


@pytest.mark.parametrize(
    'lead_iodide',
    [{'mass': 461 * ureg('mg')}, {}],
    ids=['complete', 'lead iodide without mass'],
)
def test_normalizing_a_saved_solution_again_changes_nothing(mock_pubchem, lead_iodide):
    # The classic GUI saves derived values together with the entered ones.
    first, first_warnings = normalized(
        lead_iodide_in_dmf(lead_iodide=lead_iodide, density=1.307 * ureg('g/mL'))
    )
    saved = first.m_to_dict()

    second, second_warnings = normalized(Solution.m_from_dict(saved))

    assert second.m_to_dict() == saved
    assert second_warnings == first_warnings


# Test 7: entries saved by version 1.0.7 or earlier


def salt_water_saved_by_version_1_0_7(water_density=None):
    """
    500 mL of water without density and 10 g of salt, as version 1.0.7 saved it: the
    water has no mass, so the mass of the solution is only the salt, and the density
    is that mass divided by the volume of the water.
    """
    return water_and_salt(
        water={'volume': 500 * ureg('mL'), 'density': water_density},
        salt={'mass': 10 * ureg('g')},
        mass=10 * ureg('g'),
        density=0.02 * ureg('g/mL'),
        calculated_volume=500 * ureg('mL'),
    )


@pytest.mark.parametrize(
    'data, expected',
    [
        pytest.param(
            # Amounts converted with the exact mass, within 3 % of the molar mass. The
            # density was the mass over the volume before mixing; no volume after
            # mixing is known, so there is none, and no molarity either.
            'tests/data/test_solution_legacy.archive.yaml',
            [
                (1, 'mass', 10 * ureg('g')),
                (1, 'amount_of_substance', 0.172537 * ureg('mol')),
                (None, 'density', None),
                (None, 'measured_volume', None),
                (1, 'molarity', None),
            ],
            id='saved derived values',
        ),
        pytest.param(
            salt_water_saved_by_version_1_0_7(),
            [(None, 'mass', None), (None, 'density', None)],
            id='mass without the water',
        ),
        pytest.param(
            salt_water_saved_by_version_1_0_7(water_density=1 * ureg('g/mL')),
            [(None, 'mass', 510 * ureg('g'))],
            id='mass without the water, water density entered later',
        ),
    ],
)
def test_entries_saved_by_version_1_0_7(mock_pubchem, data, expected):
    result, warnings = normalized(data)

    assert not any('do not agree' in warning for warning in warnings)
    assert_values(result, expected)
