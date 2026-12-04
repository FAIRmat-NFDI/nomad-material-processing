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


def populated(section) -> set[str]:
    """
    Names of the quantities and subsections of `section` that have a value now,
    including their aliases.

    Quantities that only have their default, quantities that NOMAD computes on access
    (`Quantity(derived=...)`) and empty subsection lists do not count. Used to keep
    entered values apart from derived ones:

    - `entered = populated(self)` as the first statement of `normalize()`, before
      `super().normalize()` and before writing any value.
    - Derive only values that are empty; unset a value only if it is not in
      `entered`. What is populated later was derived: `populated(self) - entered`.
    - `self.m_cache['entered'] = entered` keeps the set for code that runs later, e.g.
      to copy only entered values. `m_cache` is not saved; a deep copy keeps it.

    Entered values are what the raw file contains. The new NOMAD GUI writes only user
    edits into it; the classic GUI also writes derived values back, which then count
    as entered.
    """
    quantities = {
        name
        for quantity in section.m_def.all_quantities.values()
        if quantity.derived is None and section.m_is_set(quantity)
        for name in [quantity.name, *quantity.aliases]
    }
    sub_sections = {
        name
        for name, sub_section in section.m_def.all_sub_sections.items()
        if section.m_sub_section_count(sub_section) > 0
    }
    return quantities | sub_sections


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
