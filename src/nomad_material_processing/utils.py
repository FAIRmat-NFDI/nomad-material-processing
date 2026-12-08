#
# Copyright The NOMAD Authors.
#
# This file is part of NOMAD. See https://nomad-lab.eu for further info.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

RTOL = 1e-6
"""Relative tolerance for comparing physical values (smaller differences: rounding)."""


def total(values):
    """
    The sum of `values`, which raises a `TypeError` if a value is missing or there is
    none; in a relation, this means "not computable".

    Python's `sum` does not do this with pint quantities: it raises a
    `DimensionalityError` for `1 g + None`, and gives `0` without unit for no values.
    """
    values = list(values)
    if not values or any(value is None for value in values):
        raise TypeError('A value of the sum is missing.')
    return sum(values[1:], values[0])


def get_reference(upload_id, entry_id):
    return f'../uploads/{upload_id}/archive/{entry_id}#data'


def get_entry_id_from_file_name(file_name, archive):
    from nomad.utils import hash

    return hash(archive.metadata.upload_id, file_name)


def create_archive(entity, archive, file_name) -> str:
    import json

    from nomad.datamodel.context import ClientContext

    if isinstance(archive.m_context, ClientContext):
        return None
    if not archive.m_context.raw_path_exists(file_name):
        entity_entry = entity.m_to_dict(with_root_def=True)
        with archive.m_context.raw_file(file_name, 'w') as outfile:
            json.dump({'data': entity_entry}, outfile)
        archive.m_context.process_updated_raw_file(file_name)
    return get_reference(
        archive.metadata.upload_id, get_entry_id_from_file_name(file_name, archive)
    )


def molar_mass_of(pure_substance, logger=None):
    """
    The molar mass of a `PureSubstanceSection`: its `molar_mass` (PubChem molecular
    weight, natural isotope abundance), else its `molecular_mass` (PubChem exact mass,
    most abundant isotopes) times the Avogadro constant, else `None`.
    """
    from nomad.units import ureg

    if pure_substance.molar_mass is not None:
        return pure_substance.molar_mass
    if pure_substance.molecular_mass is None:
        return None
    if logger:
        logger.info(
            f'No molar mass known for "{pure_substance.name}"; using its molecular '
            'mass (most abundant isotopes) times the Avogadro constant.'
        )
    return (pure_substance.molecular_mass * ureg.N_A).to('g / mol')


def legacy_molar_mass_if_used_up_to_v1_0_7(component, logger=None):
    """
    Versions up to 1.0.7 derived `amount_of_substance` from `mass` with the exact mass
    (`pure_substance.molecular_mass` times the Avogadro constant). If the stored values
    of `component` match it, that molar mass is returned, so that they are not
    reported as values that do not agree. `None` otherwise.
    """
    import numpy as np
    from nomad.units import ureg

    substance = component.pure_substance
    if None in (component.mass, component.amount_of_substance, substance):
        return None
    if substance.molecular_mass is None:
        return None
    molar_mass = (substance.molecular_mass * ureg.N_A).to('g / mol')
    if not np.isclose(
        component.amount_of_substance, component.mass / molar_mass, rtol=RTOL, atol=0
    ):
        return None
    if logger:
        logger.info(
            f'The amount of substance of "{component.name}" was derived by version '
            '1.0.7 or earlier from the exact mass (most abundant isotopes); that molar '
            'mass is used for this component.'
        )
    return molar_mass


def pub_chem_cid(component) -> int | None:
    """
    The PubChem CID of the `pure_substance` of a component, `None` if it has no pure
    substance or no CID.
    """
    pure_substance = getattr(component, 'pure_substance', None)
    return pure_substance.pub_chem_cid if pure_substance else None
