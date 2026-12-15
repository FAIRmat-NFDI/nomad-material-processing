"""
The example solutions in `tests/data/solution_examples`, which can also be uploaded
to try the schema in the GUI, give the values stated in their header comments.
Molar masses as in the PubChem mock: NaCl 58.44, PbI2 461.0 g/mol.
"""

import os

import pytest
import yaml
from nomad.client import normalize_all, parse

from nomad_material_processing.solution.general import Solution

EXAMPLES = os.path.join(os.path.dirname(__file__), '..', 'data', 'solution_examples')


def processed(file_name):
    archive = parse(os.path.join(EXAMPLES, file_name))[0]
    normalize_all(archive)
    return archive.data


def magnitude(value, unit):
    return value.to(unit).magnitude


def by_name(sections, name):
    return next(section for section in sections if section.name == name)


def test_salt_water_stock_entered_by_weighing(mock_pubchem):
    stock = processed('salt_water_stock.archive.yaml')

    water, salt = stock.components
    assert magnitude(stock.mass, 'g') == pytest.approx(510)
    assert magnitude(stock.density, 'g/mL') == pytest.approx(1.02)
    assert magnitude(water.volume, 'mL') == pytest.approx(500)
    assert magnitude(salt.molarity, 'mol/L') == pytest.approx(10 / 58.44 / 0.5)
    assert salt.mass_fraction == pytest.approx(10 / 510)


def test_lead_iodide_entered_by_molarity(mock_pubchem):
    solution = processed('lead_iodide_in_dmf.archive.yaml')

    dmf, lead_iodide = solution.components
    assert magnitude(lead_iodide.amount_of_substance, 'mmol') == pytest.approx(10)
    assert magnitude(lead_iodide.mass, 'g') == pytest.approx(4.61)
    assert magnitude(dmf.mass, 'g') == pytest.approx(9.44)
    assert magnitude(solution.mass, 'g') == pytest.approx(14.05)
    assert magnitude(solution.density, 'g/mL') == pytest.approx(1.405)


def test_salt_entered_by_molarity_gets_its_mass(mock_pubchem):
    solution = processed('salt_water_by_concentration.archive.yaml')

    _, salt = solution.components
    salt_mass = 0.125 * 58.44  # 0.5 mol/L in 0.25 L
    assert magnitude(salt.amount_of_substance, 'mmol') == pytest.approx(125)
    assert magnitude(salt.mass, 'g') == pytest.approx(salt_mass)
    assert magnitude(solution.mass, 'g') == pytest.approx(250 + salt_mass)
    assert salt.mass_fraction == pytest.approx(salt_mass / (250 + salt_mass))


def test_lead_iodide_entered_by_amount_gets_values_per_solvent(mock_pubchem):
    solution = processed('lead_iodide_by_amount.archive.yaml')

    dmf, lead_iodide = solution.components
    assert magnitude(lead_iodide.mass, 'g') == pytest.approx(0.922)
    assert magnitude(solution.mass, 'g') == pytest.approx(1.888 + 0.922)
    # 2 mmol per 1.888 g and per 2 mL of DMF.
    assert magnitude(lead_iodide.molality, 'mol/kg') == pytest.approx(2 / 1.888)
    assert magnitude(lead_iodide.amount_per_solvent_volume, 'mol/L') == pytest.approx(
        1.0
    )
    # Without a measured volume of the solution there is no molarity.
    assert lead_iodide.molarity is None
    # Values per solvent are defined for solutes only.
    assert dmf.molality is None
    assert dmf.amount_per_solvent_volume is None


def test_diluted_stock_brings_its_share_of_water_and_salt(mock_pubchem):
    stock = processed('salt_water_stock.archive.yaml')
    with open(os.path.join(EXAMPLES, 'diluted_salt_water.archive.yaml')) as file:
        raw = yaml.safe_load(file)
    # A reference between entries resolves only within an upload, so the processed
    # stock is set in its place. The file names it by its path in the upload.
    reference = raw['data']['components'][0].pop('system')
    assert reference.endswith('solution_examples/salt_water_stock.archive.yaml#data')
    archive = parse(os.path.join(EXAMPLES, 'salt_water_stock.archive.yaml'))[0]
    archive.data = Solution.m_from_dict(raw['data'])
    archive.data.components[0].system = stock

    normalize_all(archive)

    dilution = archive.data
    portion = dilution.components[0]
    assert magnitude(portion.mass, 'g') == pytest.approx(102)
    assert portion.fraction_used == pytest.approx(0.2)
    water_share = by_name(portion.substances, 'Water')
    salt_share = by_name(portion.substances, 'Sodium chloride')
    assert magnitude(water_share.mass, 'g') == pytest.approx(100)
    assert magnitude(salt_share.mass, 'g') == pytest.approx(2)
    assert salt_share.mass_fraction == pytest.approx(2 / 202)
    # The water of the portion and the water added each count for themselves.
    water_added = by_name(dilution.components, 'Water')
    assert water_share.mass_fraction == pytest.approx(100 / 202)
    assert water_added.mass_fraction == pytest.approx(100 / 202)
    assert magnitude(salt_share.molarity, 'mol/L') == pytest.approx(2 / 58.44 / 0.2)
    assert magnitude(dilution.calculated_volume, 'mL') == pytest.approx(200)


def test_perovskite_precursor_entered_as_in_a_recipe(mock_pubchem):
    solution = processed('perovskite_precursor.archive.yaml')

    dmf, dmso, lead_iodide, mai = solution.components
    # 1 mL DMF:DMSO 4:1.
    assert magnitude(dmf.volume, 'mL') == pytest.approx(0.8)
    assert magnitude(dmso.volume, 'mL') == pytest.approx(0.2)
    # 1.2 mol/L per solvent volume, PbI2:MAI 1:1.
    assert magnitude(lead_iodide.amount_of_substance, 'mmol') == pytest.approx(1.2)
    assert magnitude(mai.amount_of_substance, 'mmol') == pytest.approx(1.2)
    assert magnitude(mai.mass, 'mg') == pytest.approx(1.2 * 158.97)


def test_salt_water_entered_by_mass_fractions_of_a_total(mock_pubchem):
    solution = processed('salt_water_by_mass_fraction.archive.yaml')

    water, salt = solution.components
    # 10 g of a 2 wt% solution.
    assert magnitude(salt.mass, 'g') == pytest.approx(0.2)
    assert magnitude(water.mass, 'g') == pytest.approx(9.8)
    assert magnitude(salt.amount_of_substance, 'mmol') == pytest.approx(
        0.2 / 58.44 * 1000
    )
