import pytest
from nomad.client import normalize_all, parse
from nomad.units import ureg
from structlog.testing import capture_logs

from nomad_material_processing.relations import populated
from nomad_material_processing.solution.general import (
    MolarConcentration,
    Solution,
    SolutionComponent,
    SolutionComponentReference,
)

# The quantities the relations connect. `populated(section) & QUANTITIES` is the set
# of these that have a value, entered or derived; other fields with a value, such as
# `name` or `pure_substance`, are left out.
QUANTITIES = {'mass', 'volume', 'density', 'amount_of_substance', 'molar_mass'}

# 1 mL of a substance with ρ = 0.8 g/mL and M = 80 g/mol weighs 800 mg and is 10 mmol.
X = {
    'mass': 800 * ureg('mg'),
    'volume': 1 * ureg('mL'),
    'density': 0.8 * ureg('g/mL'),
    'amount_of_substance': 10 * ureg('mmol'),
    'molar_mass': 80 * ureg('g/mol'),
}


def normalized_with_logs(data):
    archive = parse('tests/data/test_solution.archive.yaml')[0]
    archive.data = data
    with capture_logs() as logs:
        normalize_all(archive)
    return archive.data, logs


def create_component_X_with_given_input(entered, **kwargs):
    return SolutionComponent(**kwargs, **{name: X[name] for name in entered})


def expect_populated_from_inputs(known_afterwards, *entered):
    """One test case for each of the `entered` sets that gives `known_afterwards`."""
    return [pytest.param(e, known_afterwards, id=str(e)) for e in entered]


@pytest.mark.parametrize(
    'entered, expected',
    [
        *expect_populated_from_inputs(
            {'mass', 'volume', 'density', 'amount_of_substance', 'molar_mass'},
            {'volume', 'density', 'molar_mass'},
            {'mass', 'density', 'molar_mass'},
            {'mass', 'volume', 'molar_mass'},
            {'amount_of_substance', 'density', 'molar_mass'},
            {'amount_of_substance', 'volume', 'molar_mass'},
        ),
        *expect_populated_from_inputs(
            {'mass', 'amount_of_substance', 'molar_mass'},
            {'mass', 'molar_mass'},
            {'amount_of_substance', 'molar_mass'},
        ),
        *expect_populated_from_inputs(
            {'mass', 'volume', 'density'},
            {'volume', 'density'},
        ),
        *expect_populated_from_inputs(
            {'volume', 'molar_mass'},
            {'volume', 'molar_mass'},
        ),
    ],
)
def test_derived_quantities_of_one_component(entered, expected):
    result, _ = normalized_with_logs(
        create_component_X_with_given_input(entered, name='X')
    )

    assert populated(result) & QUANTITIES == expected


@pytest.mark.parametrize(
    'entered, expected',
    [
        *expect_populated_from_inputs(
            (
                {'mass', 'volume', 'density', 'amount_of_substance', 'molar_mass'},
                {'mass', 'amount_of_substance', 'molar_mass'},
            ),
            ({'volume', 'density', 'molar_mass'}, {'mass', 'molar_mass'}),
            (
                {'volume', 'density', 'molar_mass'},
                {'amount_of_substance', 'molar_mass'},
            ),
        ),
        *expect_populated_from_inputs(
            (
                {'mass', 'amount_of_substance', 'molar_mass'},
                {'mass', 'amount_of_substance', 'molar_mass'},
            ),
            ({'mass', 'molar_mass'}, {'amount_of_substance', 'molar_mass'}),
        ),
    ],
)
def test_derived_quantities_of_two_components(mock_pubchem, entered, expected):
    solvent, solute = entered
    result, _ = normalized_with_logs(
        Solution(
            components=[
                create_component_X_with_given_input(solvent, substance_name='Water'),
                create_component_X_with_given_input(
                    solute, substance_name='Lead Iodide', component_role='Solute'
                ),
            ]
        )
    )

    assert (
        populated(result.components[0]) & QUANTITIES,
        populated(result.components[1]) & QUANTITIES,
    ) == expected
    assert (
        populated(result.solvents[0]) & QUANTITIES,
        populated(result.solutes[0]) & QUANTITIES,
    ) == expected
    assert result.mass is not None


@pytest.mark.parametrize(
    'entered, expected',
    [
        (
            {'mass': 800 * ureg('mg'), 'volume': 1 * ureg('mL')},
            {'density': 0.8 * ureg('g/mL'), 'amount_of_substance': 10 * ureg('mmol')},
        ),
        (
            {'amount_of_substance': 10 * ureg('mmol'), 'density': 0.8 * ureg('g/mL')},
            {'mass': 800 * ureg('mg'), 'volume': 1 * ureg('mL')},
        ),
    ],
)
def test_derived_values(entered, expected):
    result, _ = normalized_with_logs(
        SolutionComponent(name='X', molar_mass=80 * ureg('g/mol'), **entered)
    )

    for name, value in expected.items():
        assert getattr(result, name).to(value.units).magnitude == pytest.approx(
            value.magnitude
        ), name


@pytest.mark.parametrize(
    'substance, entered_molar_mass, expected_molar_mass',
    [
        ('N,N-Dimethylformamide', None, 73.09 * ureg('g/mol')),
        ('N,N-Dimethylformamide', 80 * ureg('g/mol'), 80 * ureg('g/mol')),
        ('Water Without Molecular Weight', None, 18.0106 * ureg('g/mol')),
    ],
    ids=['PubChem molecular weight', 'entered', 'PubChem exact mass'],
)
def test_molar_mass_sources(
    mock_pubchem, substance, entered_molar_mass, expected_molar_mass
):
    result, _ = normalized_with_logs(
        SolutionComponent(
            substance_name=substance,
            molar_mass=entered_molar_mass,
            mass=800 * ureg('mg'),
        )
    )

    assert result.molar_mass.to('g/mol').magnitude == pytest.approx(
        expected_molar_mass.to('g/mol').magnitude, rel=1e-4
    )
    expected_amount = 800 * ureg('mg') / expected_molar_mass
    assert result.amount_of_substance.to('mmol').magnitude == pytest.approx(
        expected_amount.to('mmol').magnitude, rel=1e-4
    )


@pytest.mark.parametrize(
    'entered, expected_message',
    [
        (
            {
                'mass': 900 * ureg('mg'),
                'volume': 1 * ureg('mL'),
                'density': X['density'],
                'molar_mass': X['molar_mass'],
            },
            'do not agree',
        ),
        (
            {
                'mass': X['mass'],
                'amount_of_substance': 12 * ureg('mmol'),
                'molar_mass': X['molar_mass'],
            },
            'do not agree',
        ),
        ({'mass': X['mass']}, 'enter its molar mass'),
    ],
    ids=['m ≠ ρ · V', 'n ≠ m / M', 'no molar mass'],
)
def test_warnings(entered, expected_message):
    result, logs = normalized_with_logs(SolutionComponent(name='X', **entered))

    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert len(warnings) == 1
    assert expected_message in warnings[0]
    assert populated(result) & QUANTITIES == set(entered)


def test_measured_values_that_agree_within_1_percent_are_accepted():
    # 802.4 mg weighed, 0.3 % more than 0.8 g/mL · 1 mL.
    result, logs = normalized_with_logs(
        SolutionComponent(
            name='X',
            mass=802.4 * ureg('mg'),
            volume=X['volume'],
            density=X['density'],
            molar_mass=X['molar_mass'],
        )
    )

    assert [entry for entry in logs if entry['log_level'] == 'warning'] == []
    assert result.mass.to('mg').magnitude == pytest.approx(802.4)
    # n = m / M = 802.4 mg / 80 g/mol
    assert result.amount_of_substance.to('mmol').magnitude == pytest.approx(10.03)


def test_values_saved_by_version_1_0_7_or_earlier_are_accepted(mock_pubchem):
    archive = parse('tests/data/test_solution_legacy.archive.yaml')[0]
    with capture_logs() as logs:
        normalize_all(archive)

    salt = archive.data.components[1]
    assert salt.mass.to('g').magnitude == pytest.approx(10)
    assert salt.amount_of_substance.to('mol').magnitude == pytest.approx(0.172537)
    assert [entry for entry in logs if 'do not agree' in entry['event']] == []
    # Water and sodium chloride, each in `components` and in `solvents` or `solutes`.
    assert [
        entry['log_level']
        for entry in logs
        if 'version 1.0.7 or earlier' in entry['event']
    ] == ['info'] * 4


def salt_water(**entered):
    """500 g of water and 10 g of sodium chloride, weighed."""
    stock, _ = normalized_with_logs(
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
            **entered,
        )
    )
    return stock


@pytest.mark.parametrize(
    'stock, portion, expected_salt',
    [
        ({}, {'mass': 102 * ureg('g')}, 2 * ureg('g')),
        (
            {'measured_volume': 500 * ureg('mL')},
            {'volume': 100 * ureg('mL')},
            2 * ureg('g'),
        ),
        ({}, {'fraction_used': 1}, 10 * ureg('g')),
        ({}, {'volume': 100 * ureg('mL')}, None),
        ({}, {}, None),
    ],
    ids=[
        'weighed portion',
        'pipetted portion, measured volume of the stock',
        'added to in its vessel',
        'pipetted portion, volume of the stock not measured',
        'nothing entered',
    ],
)
def test_salt_taken_over_from_a_stock_solution(
    mock_pubchem, stock, portion, expected_salt
):
    result, _ = normalized_with_logs(
        Solution(
            components=[
                SolutionComponentReference(system=salt_water(**stock), **portion)
            ]
        )
    )

    if expected_salt is None:
        assert result.solutes == []
    else:
        assert result.solutes[0].mass.to('g').magnitude == pytest.approx(
            expected_salt.to('g').magnitude
        )


def test_portion_larger_than_the_solution_is_kept_with_a_warning(mock_pubchem):
    stock = salt_water(measured_volume=500 * ureg('mL'))
    result, logs = normalized_with_logs(
        Solution(
            components=[
                SolutionComponentReference(system=stock, volume=600 * ureg('mL'))
            ]
        )
    )

    assert result.components[0].volume.to('mL').magnitude == pytest.approx(600)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert any('than the solution contains' in warning for warning in warnings)


def lead_iodide_in_dmf(lead_iodide=None, **entered):
    """1 mL of DMF (0.944 g/mL) and 461 mg of lead iodide: 1.405 g of solution."""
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
        **entered,
    )


@pytest.mark.parametrize(
    'entered, expected',
    [
        (
            {},
            {
                'mass': 1.405 * ureg('g'),
                'measured_volume': None,
                'density': None,
                # lead iodide was weighed: no volume before mixing
                'calculated_volume': None,
            },
        ),
        (
            {'density': 1.307 * ureg('g/mL')},
            {'mass': 1.405 * ureg('g'), 'measured_volume': 1.075 * ureg('mL')},
        ),
        (
            {'measured_volume': 1.075 * ureg('mL')},
            {'mass': 1.405 * ureg('g'), 'density': 1.307 * ureg('g/mL')},
        ),
        (
            {'lead_iodide': {}},
            {'mass': None},
        ),
    ],
    ids=[
        'components only',
        'density entered',
        'volume entered',
        'component without mass',
    ],
)
def test_mass_volume_and_density_of_a_solution(mock_pubchem, entered, expected):
    result, _ = normalized_with_logs(lead_iodide_in_dmf(**entered))

    for name, value in expected.items():
        if value is None:
            assert getattr(result, name) is None, name
        else:
            assert getattr(result, name).to(value.units).magnitude == pytest.approx(
                value.magnitude, rel=1e-3
            ), name


def test_disagreeing_values_of_a_solution_are_kept_with_a_warning(mock_pubchem):
    # 1.307 g/mL · 1.2 mL = 1.568 g, but the components weigh 1.405 g.
    result, logs = normalized_with_logs(
        lead_iodide_in_dmf(
            measured_volume=1.2 * ureg('mL'), density=1.307 * ureg('g/mL')
        )
    )

    assert result.mass is None
    assert result.measured_volume.to('mL').magnitude == pytest.approx(1.2)
    assert result.density.to('g/mL').magnitude == pytest.approx(1.307)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert [warning for warning in warnings if 'do not agree' in warning] != []


def test_component_without_mass_is_reported_once(mock_pubchem):
    _, logs = normalized_with_logs(lead_iodide_in_dmf(lead_iodide={}))

    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    assert len(warnings) == 1
    assert 'is not derived' in warnings[0]


@pytest.mark.parametrize(
    'entered, expected',
    [
        (
            {'density': 1.307 * ureg('g/mL')},
            {
                'molarity': 0.930 * ureg('mol/L'),
                'mass_concentration': 428.8 * ureg('g/L'),
                'molality': 1.059 * ureg('mol/kg'),
                'amount_per_solvent_volume': 1.000 * ureg('mol/L'),
            },
        ),
        (
            {},
            {
                'molarity': None,
                'mass_concentration': None,
                'molality': 1.059 * ureg('mol/kg'),
                'amount_per_solvent_volume': 1.000 * ureg('mol/L'),
            },
        ),
    ],
    ids=['volume of the solution known', 'volume of the solution not known'],
)
def test_concentrations_of_a_solute(mock_pubchem, entered, expected):
    # 1 mmol of lead iodide; 1.075 mL of solution; 0.944 g and 1 mL of DMF.
    result, _ = normalized_with_logs(lead_iodide_in_dmf(**entered))

    lead_iodide = result.solutes[0]
    for name, value in expected.items():
        if value is None:
            assert getattr(lead_iodide, name) is None, name
        else:
            assert getattr(lead_iodide, name).to(
                value.units
            ).magnitude == pytest.approx(value.magnitude, rel=1e-3), name


def test_concentration_after_dilution(mock_pubchem):
    # A fifth of the salt water (2 g of sodium chloride), diluted to 200 mL.
    result, _ = normalized_with_logs(
        Solution(
            measured_volume=200 * ureg('mL'),
            components=[
                SolutionComponentReference(
                    system=salt_water(measured_volume=500 * ureg('mL')),
                    volume=100 * ureg('mL'),
                ),
                SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
            ],
        )
    )

    expected = 2 * ureg('g') / (58.44 * ureg('g/mol')) / (200 * ureg('mL'))
    assert result.solutes[0].molarity.to('mol/L').magnitude == pytest.approx(
        expected.to('mol/L').magnitude, rel=1e-3
    )


def test_fractions_of_the_substances(mock_pubchem):
    # 12.92 mmol of DMF (0.944 g) and 1 mmol of lead iodide (0.461 g); the lead
    # iodide was weighed, so there is no volume and no volume fraction.
    result, _ = normalized_with_logs(lead_iodide_in_dmf())

    dmf, lead_iodide = result.solvents[0], result.solutes[0]
    assert lead_iodide.mole_fraction == pytest.approx(0.0719, rel=1e-3)
    assert dmf.mole_fraction == pytest.approx(0.9281, rel=1e-3)
    assert lead_iodide.mass_fraction == pytest.approx(0.328, rel=1e-3)
    assert dmf.mass_fraction == pytest.approx(0.672, rel=1e-3)
    assert lead_iodide.volume_fraction is None
    assert dmf.volume_fraction is None


@pytest.mark.parametrize(
    'lead_iodide_mole_fraction, expected_dmf_mole_fraction, expected_warning',
    [(0.07, 0.93, None), (1.2, None, None)],
    ids=['last fraction is 1 minus the others', 'fractions above 1'],
)
def test_entered_mole_fractions_add_up_to_1(
    mock_pubchem,
    lead_iodide_mole_fraction,
    expected_dmf_mole_fraction,
    expected_warning,
):
    result, logs = normalized_with_logs(
        lead_iodide_in_dmf(lead_iodide={'mole_fraction': lead_iodide_mole_fraction})
    )

    dmf = result.solvents[0]
    if expected_dmf_mole_fraction is None:
        assert dmf.mole_fraction is None
    else:
        assert dmf.mole_fraction == pytest.approx(expected_dmf_mole_fraction)
    warnings = [entry['event'] for entry in logs if entry['log_level'] == 'warning']
    if expected_warning is not None:
        assert any(expected_warning in warning for warning in warnings)


def test_values_in_the_solution_are_shown_on_the_components(mock_pubchem):
    result, _ = normalized_with_logs(lead_iodide_in_dmf(density=1.307 * ureg('g/mL')))

    dmf, lead_iodide = result.components
    assert lead_iodide.molarity.to('mol/L').magnitude == pytest.approx(0.930, rel=1e-3)
    assert lead_iodide.mass_fraction == pytest.approx(0.328, rel=1e-3)
    assert dmf.mole_fraction == pytest.approx(0.9281, rel=1e-3)


def test_a_component_shows_its_contribution_to_a_substance_from_two_sources(
    mock_pubchem,
):
    # 100 g of water added directly, and 100 g with a fifth of the salt water.
    result, _ = normalized_with_logs(
        Solution(
            measured_volume=200 * ureg('mL'),
            components=[
                SolutionComponentReference(
                    system=salt_water(measured_volume=500 * ureg('mL')),
                    volume=100 * ureg('mL'),
                ),
                SolutionComponent(substance_name='Water', mass=100 * ureg('g')),
            ],
        )
    )

    water_added, water_in_solution = result.components[1], result.solvents[0]
    assert water_in_solution.molarity.to('mol/L').magnitude == pytest.approx(
        2 * water_added.molarity.to('mol/L').magnitude, rel=1e-3
    )


def test_measured_concentration_serves_as_molarity(mock_pubchem):
    # 0.930 mol/L in 1.075 mL of solution: 1 mmol of lead iodide.
    result, _ = normalized_with_logs(
        lead_iodide_in_dmf(
            lead_iodide={
                'molar_concentration': MolarConcentration(
                    measured_concentration=0.930 * ureg('mol/L')
                )
            },
            measured_volume=1.075 * ureg('mL'),
        )
    )

    assert result.solutes[0].amount_of_substance.to('mmol').magnitude == (
        pytest.approx(1.0, rel=1e-3)
    )


@pytest.mark.parametrize(
    'lead_iodide, solution',
    [
        ({'amount_per_solvent_volume': 1.0 * ureg('mol/L')}, {}),
        ({'molarity': 0.930 * ureg('mol/L')}, {'measured_volume': 1.075 * ureg('mL')}),
    ],
    ids=['amount per solvent volume', 'molarity'],
)
def test_amount_and_mass_from_an_entered_concentration(
    mock_pubchem, lead_iodide, solution
):
    # 1 mL of DMF: 1.0 mol/L per solvent volume, or 0.930 mol/L in 1.075 mL of
    # solution, is 1 mmol of lead iodide (461 mg).
    result, _ = normalized_with_logs(
        lead_iodide_in_dmf(lead_iodide=lead_iodide, **solution)
    )

    component = result.components[1]
    assert component.amount_of_substance.to('mmol').magnitude == pytest.approx(
        1.0, rel=1e-3
    )
    assert component.mass.to('mg').magnitude == pytest.approx(461, rel=1e-3)
    assert result.mass.to('g').magnitude == pytest.approx(1.405, rel=1e-3)


def warnings_in(logs):
    return [entry['event'] for entry in logs if entry['log_level'] == 'warning']


@pytest.mark.parametrize(
    'lead_iodide',
    [{'mass': 461 * ureg('mg')}, {}],
    ids=['complete', 'lead iodide without mass'],
)
def test_normalizing_a_saved_solution_again_changes_nothing(mock_pubchem, lead_iodide):
    # The classic GUI saves derived values together with the entered ones.
    first, first_logs = normalized_with_logs(
        lead_iodide_in_dmf(lead_iodide=lead_iodide, density=1.307 * ureg('g/mL'))
    )
    saved = first.m_to_dict()

    second, second_logs = normalized_with_logs(Solution.m_from_dict(saved))

    assert second.m_to_dict() == saved
    assert warnings_in(second_logs) == warnings_in(first_logs)


def test_derived_values_follow_an_edit_of_the_entered_values(mock_pubchem):
    # The raw file holds only the entered values; DMF: 1 mL at 0.944 g/mL.
    raw = lead_iodide_in_dmf().m_to_dict()
    dmf = raw['components'][0]

    dmf['volume'] = 0.002  # liter
    result, _ = normalized_with_logs(Solution.m_from_dict(raw))
    assert result.components[0].mass.to('g').magnitude == pytest.approx(1.888)
    assert result.mass.to('g').magnitude == pytest.approx(2.349)

    del dmf['volume']
    dmf['mass'] = 0.000944  # kilogram
    result, _ = normalized_with_logs(Solution.m_from_dict(raw))
    assert result.components[0].volume.to('mL').magnitude == pytest.approx(1)
    assert result.mass.to('g').magnitude == pytest.approx(1.405)
