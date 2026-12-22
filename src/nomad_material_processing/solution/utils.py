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
import json
import math
from typing import TYPE_CHECKING

import yaml

from nomad_material_processing.relations import NotApplicable
from nomad_material_processing.utils import RTOL, total

if TYPE_CHECKING:
    from nomad.datamodel import EntryArchive


def inverse_of_fraction(fraction: float, others):
    """
    The value that is `fraction` of the total of itself and `others`: the inverse of
    fraction = value / Σ values. The total contains the value that is looked for, so
    it is written with the others: value = fraction / (1 - fraction) · Σ others.
    """
    if fraction is not None and not 0 <= fraction < 1:
        raise NotApplicable
    return fraction / (1 - fraction) * total(others)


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


def density_from_volume_before_mixing_up_to_v1_0_7(solution) -> bool:
    """
    Versions up to 1.0.7 saved the density of a solution without a measured volume as
    its mass divided by `calculated_volume`, the sum of the volumes the components had
    before mixing. Later versions relate the density only to the measured volume, the
    volume after mixing, so such a density would make up a measured volume. True if
    no volume was measured and the saved density, mass and `calculated_volume` match
    this formula; later versions save no such density.
    """
    import numpy as np

    saved = [solution.mass, solution.density, solution.calculated_volume]
    if solution.measured_volume is not None or any(value is None for value in saved):
        return False
    return bool(
        np.isclose(
            solution.density,
            solution.mass / solution.calculated_volume,
            rtol=RTOL,
            atol=0,
        )
    )


def get_reference(upload_id, entry_id):
    return f'../uploads/{upload_id}/archive/{entry_id}'


def get_entry_id(upload_id, filename):
    from nomad.utils import hash

    return hash(upload_id, filename)


def get_hash_ref(upload_id, filename):
    return f'{get_reference(upload_id, get_entry_id(upload_id, filename))}#data'


def nan_equal(a, b):
    """
    Compare two values with NaN values.
    """
    if isinstance(a, float) and isinstance(b, float):
        return a == b or (math.isnan(a) and math.isnan(b))
    elif isinstance(a, dict) and isinstance(b, dict):
        return dict_nan_equal(a, b)
    elif isinstance(a, list) and isinstance(b, list):
        return list_nan_equal(a, b)
    else:
        return a == b


def list_nan_equal(list1, list2):
    """
    Compare two lists with NaN values.
    """
    if len(list1) != len(list2):
        return False
    for a, b in zip(list1, list2):
        if not nan_equal(a, b):
            return False
    return True


def dict_nan_equal(dict1, dict2):
    """
    Compare two dictionaries with NaN values.
    """
    if set(dict1.keys()) != set(dict2.keys()):
        return False
    for key in dict1:
        if not nan_equal(dict1[key], dict2[key]):
            return False
    return True


def create_archive(  # noqa: PLR0913
    entry_dict, context, filename, file_type, logger, *, overwrite: bool = False
):
    from nomad.datamodel.context import ClientContext

    file_exists = context.raw_path_exists(filename)
    dicts_are_equal = None
    if isinstance(context, ClientContext):
        return None
    if file_exists:
        with context.raw_file(filename, 'r') as file:
            existing_dict = yaml.safe_load(file)
            dicts_are_equal = dict_nan_equal(existing_dict, entry_dict)
    if not file_exists or overwrite or dicts_are_equal:
        with context.raw_file(filename, 'w') as newfile:
            if file_type == 'json':
                json.dump(entry_dict, newfile)
            elif file_type == 'yaml':
                yaml.dump(entry_dict, newfile)
        context.upload.process_updated_raw_file(filename, allow_modify=True)
    elif file_exists and not overwrite and not dicts_are_equal:
        logger.error(
            f'{filename} archive file already exists. '
            f'You are trying to overwrite it with a different content. '
            f'To do so, remove the existing archive and click reprocess again.'
        )
    return get_hash_ref(context.upload_id, filename)


def create_unique_filename(
    archive: 'EntryArchive',
    prefix: str = 'unnamed',
    suffix: str = 'archive.json',
):
    """
    Create a unique filename of the form '{prefix}_{iterator}.{suffix}'. If the filename
    already exists, the iterator is incremented until a unique filename is found.

    Args:
        archive: The archive object.
        prefix: Part of the filename before the iterator. Default is 'Unnamed'.
        suffix: Usually the file extension. Default is 'archive.json'.
    """
    i = 0

    def template(i):
        return f'{prefix}_{i}.{suffix}'

    if not archive.m_context.raw_path_exists(template(i)):
        return template(i)
    while True:
        i += 1
        if not archive.m_context.raw_path_exists(template(i)):
            return template(i)
