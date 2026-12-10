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


def components_left_out_of_mass_up_to_v1_0_7(solution) -> list[str]:
    """
    Versions up to 1.0.7 summed the mass of a solution only over the components that
    had a mass and left out the others, e.g. a solvent given by its volume without
    density, and saved its density as that mass divided by the measured volume, else
    by `calculated_volume`, which was the sum of the volumes the components had. Their
    GUI could edit none of the three. If the saved mass, density and
    `calculated_volume` all match these formulas while components have no mass,
    returns the names of those components, else nothing. Later versions save no
    `calculated_volume` that leaves out a component without volume, and the new GUI
    saves none at all.
    """
    import numpy as np

    saved = [solution.mass, solution.density, solution.calculated_volume]
    if any(value is None for value in saved):
        return []
    masses = [c.mass for c in solution.components if c.mass is not None]
    volumes = [c.volume for c in solution.components if c.volume is not None]
    left_out = [
        c.name or f'component {number}'
        for number, c in enumerate(solution.components, start=1)
        if c.mass is None
    ]
    if not masses or not left_out or not volumes:
        return []
    if not np.isclose(solution.calculated_volume, total(volumes), rtol=RTOL, atol=0):
        return []
    volume = solution.measured_volume or solution.calculated_volume
    if not np.isclose(solution.mass, total(masses), rtol=RTOL, atol=0):
        return []
    if not np.isclose(solution.density, solution.mass / volume, rtol=RTOL, atol=0):
        return []
    return left_out


def pub_chem_cid(component) -> int | None:
    """
    The PubChem CID of the `pure_substance` of a component, `None` if it has no pure
    substance or no CID.
    """
    pure_substance = getattr(component, 'pure_substance', None)
    return pure_substance.pub_chem_cid if pure_substance else None
