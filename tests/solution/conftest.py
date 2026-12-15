import pytest
from nomad.datamodel.metainfo.basesections import PubChemPureSubstanceSection

# Values as returned by PubChem (PUG REST property table). `molecular_mass` holds
# PubChem's ExactMass (Da), `molar_mass` its MolecularWeight (g/mol).
PUBCHEM_RECORDS = [
    dict(
        pub_chem_cid=962,
        name='Water',
        iupac_name='oxidane',
        molecular_formula='H2O',
        molecular_mass=18.010564683,
        molar_mass=18.015,
    ),
    dict(
        pub_chem_cid=5234,
        name='Sodium Chloride',
        iupac_name='sodium chloride',
        molecular_formula='ClNa',
        molecular_mass=57.9586220,
        molar_mass=58.44,
    ),
    dict(
        pub_chem_cid=24931,
        name='Lead Iodide',
        iupac_name='diiodolead',
        molecular_formula='I2Pb',
        molecular_mass=461.78560,
        molar_mass=461.0,
    ),
    dict(
        pub_chem_cid=6228,
        name='N,N-Dimethylformamide',
        iupac_name='N,N-dimethylformamide',
        molecular_formula='C3H7NO',
        molecular_mass=73.052763847,
        molar_mass=73.09,
    ),
    dict(
        pub_chem_cid=679,
        name='Dimethyl Sulfoxide',
        iupac_name='methylsulfinylmethane',
        molecular_formula='C2H6OS',
        molecular_mass=78.01393598,
        molar_mass=78.14,
    ),
    # Not a PubChem record: methylammonium iodide (CH3NH3I) with its formula and
    # masses, for perovskite precursor solutions.
    dict(
        pub_chem_cid=None,
        name='Methylammonium Iodide',
        molecular_formula='CH6IN',
        molecular_mass=158.95449,
        molar_mass=158.97,
    ),
    # Not a PubChem record: a substance known only by its exact mass, as in archives
    # or manual entries without a molecular weight.
    dict(
        pub_chem_cid=None,
        name='Water Without Molecular Weight',
        molecular_formula='H2O',
        molecular_mass=18.010564683,
    ),
]


def _find_record(section):
    for record in PUBCHEM_RECORDS:
        if section.pub_chem_cid is not None:
            if record['pub_chem_cid'] == section.pub_chem_cid:
                return record
        elif section.name and record['name'].lower() == section.name.lower():
            return record
    return None


@pytest.fixture
def mock_pubchem(monkeypatch):
    """
    Replace the PubChem lookup of `PubChemPureSubstanceSection` with the records
    above, so that tests run without network access. Like the real lookup, only
    fields that are not set yet are filled.
    """

    def normalize(self, archive, logger):
        record = _find_record(self)
        if record is None:
            if logger is not None:
                logger.warning(f'No PubChem record found for "{self.name}".')
            return
        for name, value in record.items():
            if value is not None and getattr(self, name, None) is None:
                setattr(self, name, value)
        if self.pub_chem_cid is not None:
            self.pub_chem_link = (
                f'https://pubchem.ncbi.nlm.nih.gov/compound/{self.pub_chem_cid}'
            )

    monkeypatch.setattr(PubChemPureSubstanceSection, 'normalize', normalize)
