from typing import TYPE_CHECKING

from nomad.datamodel.data import (
    ArchiveSection,
    EntryData,
    EntryDataCategory,
)
from nomad.datamodel.metainfo.annotations import (
    ELNAnnotation,
    Filter,
    SectionProperties,
)
from nomad.datamodel.metainfo.basesections import (
    Component,
    CompositeSystem,
    CompositeSystemReference,
    InstrumentReference,
    Process,
    ProcessStep,
    PubChemPureSubstanceSection,
    PureSubstanceComponent,
    SystemComponent,
)
from nomad.metainfo import (
    Category,
    Datetime,
    MEnum,
    Quantity,
    SchemaPackage,
    Section,
    SubSection,
)
from nomad.units import ureg

from nomad_material_processing import relations
from nomad_material_processing.relations import relation, total
from nomad_material_processing.solution.utils import (
    create_archive,
    create_unique_filename,
)
from nomad_material_processing.utils import (
    legacy_molar_mass_if_used_up_to_v1_0_7,
    molar_mass_of,
    populated,
)

if TYPE_CHECKING:
    from nomad.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

from nomad.config import config

m_package = SchemaPackage(
    aliases=[
        'nomad_material_processing.solution',
    ],
)

configuration = config.get_plugin_entry_point(
    'nomad_material_processing.solution:schema'
)


class SolutionCategory(EntryDataCategory):
    """
    Category for entry schemas related to solutions.
    """

    m_def = Category(
        label='Solutions',
        categories=[EntryDataCategory],
    )


class MolarConcentration(ArchiveSection):
    """
    The molar concentration of a component in a solution.
    """

    m_def = Section(
        description='The molar concentration of a component in a solution.',
    )
    calculated_concentration = Quantity(
        type=float,
        description="""
        The amount of substance of the component divided by the sum of the volumes of
        all components before mixing. Kept for existing entries; see `molarity` for the
        amount per volume of the final solution and `amount_per_solvent_volume` for the
        amount per volume of the solvents.
        """,
        a_eln=ELNAnnotation(
            defaultDisplayUnit='mol / liter',
        ),
        unit='mol / liter',
    )
    measured_concentration = Quantity(
        type=float,
        description="""
        The concentration observed or measured with some characterization technique.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='mol / liter',
            minValue=0,
        ),
        unit='mol / liter',
    )


class SolutionStorage(ArchiveSection):
    """
    Section for description of solution storage conditions.
    """

    m_def = Section(
        description='The storage conditions of the solution.',
    )
    start_date = Quantity(
        type=Datetime,
        description='The start date and time of the storage.',
        a_eln=ELNAnnotation(
            component='DateTimeEditQuantity',
        ),
    )
    end_date = Quantity(
        type=Datetime,
        description='The expiry date and time of the storage.',
        a_eln=ELNAnnotation(
            component='DateTimeEditQuantity',
        ),
    )
    temperature = Quantity(
        type=float,
        description='The temperature of the storage.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='celsius',
        ),
        unit='kelvin',
    )
    atmosphere = Quantity(
        type=str,
        description='The atmosphere of the storage.',
        a_eln=ELNAnnotation(
            component='EnumEditQuantity',
            props=dict(
                suggestions=['Ar', 'N2', 'Air'],
            ),
        ),
    )
    comments = Quantity(
        type=str,
        a_eln=ELNAnnotation(
            component='RichTextEditQuantity',
        ),
    )


class BaseSolutionComponent(Component):
    """
    Base class for a component added to the solution.
    """

    volume = Quantity(
        type=float,
        description="""
        Before mixing: the volume of the component as added, for example as pipetted.
        Entered, or derived from its mass and density.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='milliliter',
            minValue=0,
        ),
        unit='liter',
    )


class SolutionComponent(PureSubstanceComponent, BaseSolutionComponent):
    """
    Section for a component added to the solution.
    """

    m_def = Section(
        description='A component added to the solution.',
        a_eln=ELNAnnotation(
            properties=SectionProperties(
                order=[
                    'name',
                    'substance_name',
                    'component_role',
                    # before mixing
                    'volume',
                    'density',
                    'mass',
                    'molar_mass',
                    'amount_of_substance',
                    # in the final solution
                    'molarity',
                    'mass_concentration',
                    'molality',
                    'amount_per_solvent_volume',
                    'mole_fraction',
                    'volume_fraction',
                    'molar_concentration',
                ],
                visible=Filter(
                    exclude=[
                        'mass_fraction',
                    ],
                ),
            ),
        ),
    )
    component_role = Quantity(
        type=MEnum(
            'Solvent',
            'Solute',
        ),
        default='Solvent',
        description="""
        The role of the component added to the solution.
        | role | description |
        | ------------- | ----------- |
        | Solvent       | The term applied to the whole initial liquid phase containing the extractant. |
        | Solute        | The minor component of a solution which is regarded as having been dissolved by the solvent. |
        """,  # noqa: E501
        a_eln=ELNAnnotation(
            component='EnumEditQuantity',
        ),
    )
    mass = Quantity(
        type=float,
        description="""
        Before mixing: the mass of the component as added, without the container.
        Entered, or derived from `volume` and `density`, or from `amount_of_substance`
        and the molar mass (see `molar_mass`). An entered value is never replaced.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )
    amount_of_substance = Quantity(
        link='https://doi.org/10.1351/goldbook.A00297',
        type=float,
        description="""
        Before mixing: the amount of substance of the component as added. Entered, or
        derived from `mass` and the molar mass (see `molar_mass`).
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='mole',
            minValue=0,
        ),
        unit='mole',
    )
    density = Quantity(
        type=float,
        description="""
        Before mixing: the density of the component as added. Entered, or derived from
        `mass` and `volume`.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram / milliliter',
            minValue=0,
        ),
        unit='gram / milliliter',
    )
    molar_mass = Quantity(
        type=float,
        description="""
        Before mixing: the molar mass of the substance, used to convert between `mass`
        and `amount_of_substance`. Entered, or taken from `pure_substance.molar_mass`
        (PubChem molecular weight, natural isotope abundance). If that is missing,
        `pure_substance.molecular_mass` (PubChem exact mass of the most abundant
        isotopes) times the Avogadro constant is used. An entered value is never
        replaced.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram / mole',
            minValue=0,
        ),
        unit='gram / mole',
    )
    molarity = Quantity(
        type=float,
        description="""
        In the final solution: the amount of substance of the component per volume of
        the solution after mixing. Entered, or derived from `amount_of_substance` and
        the volume of the solution.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='mole / liter',
            minValue=0,
        ),
        unit='mole / liter',
    )
    mass_concentration = Quantity(
        type=float,
        description="""
        In the final solution: the mass of the component per volume of the solution
        after mixing. Entered, or derived from `mass` and the volume of the solution.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram / liter',
            minValue=0,
        ),
        unit='gram / liter',
    )
    molality = Quantity(
        type=float,
        description="""
        In the final solution: the amount of substance of the component per mass of all
        solvents before mixing. Entered, or derived from `amount_of_substance` and the
        masses of the solvents.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='mole / kilogram',
            minValue=0,
        ),
        unit='mole / kilogram',
    )
    amount_per_solvent_volume = Quantity(
        type=float,
        description="""
        In the final solution: the amount of substance of the component per volume of
        all solvents before mixing. Not the same as `molarity`, which refers to the
        volume of the solution after mixing. Entered, or derived from
        `amount_of_substance` and the volumes of the solvents.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='mole / liter',
            minValue=0,
        ),
        unit='mole / liter',
    )
    mole_fraction = Quantity(
        type=float,
        description="""
        In the final solution: the amount of substance of the component divided by the
        sum over all components. Entered, or derived when the amounts of all components
        are known.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )
    volume_fraction = Quantity(
        type=float,
        description="""
        In the final solution: the volume of the component divided by the sum of the
        volumes of all components, all taken before mixing. Only with volumes before
        mixing do the fractions sum to 1; the volume of the component divided by the
        volume of the solution is a different quantity, because volumes are not
        additive. Entered, or derived when the volumes of all components are known.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )
    molar_concentration = SubSection(section_def=MolarConcentration)
    pure_substance = SubSection(section_def=PubChemPureSubstanceSection)

    @relation('mass', 'volume', 'density')
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case 'mass':
                return self.density * self.volume
            case 'volume':
                return self.mass / self.density
            case 'density':
                return self.mass / self.volume

    @relation('amount_of_substance', 'mass')
    def r2(self, solve_for):
        """n = m / M"""
        match solve_for:
            case 'amount_of_substance':
                return self.mass / self.molar_mass
            case 'mass':
                return self.amount_of_substance * self.molar_mass

    def calculate_molar_concentration(
        self, volume: Quantity, logger: 'BoundLogger' = None
    ) -> None:
        """
        Calculate the molar concentration of the component in a given volume of
        solution.

        Args:
            volume (Quantity): The volume of the solution.
            logger (BoundLogger): A structlog logger.
        """
        if not volume:
            if logger:
                logger.warning(
                    f'Volume of the solution is missing, can not calculate the '
                    f'concentration of the component {self.name}.'
                )
            return
        if not self.molar_concentration:
            self.molar_concentration = MolarConcentration()
        if self.amount_of_substance:
            self.molar_concentration.calculated_concentration = (
                self.amount_of_substance / volume
            )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Looks up the substance in PubChem if only its name is given and derives the
        missing values of mass, volume, density and amount of substance. Entered
        values are never changed.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        entered = populated(self)
        if self.substance_name and self.pure_substance is None:
            self.pure_substance = PubChemPureSubstanceSection(name=self.substance_name)
            self.pure_substance.normalize(archive, logger)
        if self.molar_mass is None and self.pure_substance is not None:
            molar_mass = legacy_molar_mass_if_used_up_to_v1_0_7(self, logger)
            if molar_mass is None:
                molar_mass = molar_mass_of(self.pure_substance, logger)
            self.molar_mass = molar_mass
        relations.derive_values(self, entered, logger)
        if self.molar_mass is None and self.mass and not self.amount_of_substance:
            logger.warning(
                f'Could not calculate moles of the "{self.name}" as molecular '
                'mass is missing.'
            )
        super().normalize(archive, logger)


class Solution(CompositeSystem, EntryData):
    """
    Section for decribing liquid solutions.
    """

    # TODO make the solvents, solutes, and elemental_composition subsection noneditable.
    m_def = Section(
        categories=[SolutionCategory],
        description='A homogeneous liquid mixture composed of two or more substances.',
        a_eln=ELNAnnotation(
            properties=SectionProperties(
                order=[
                    'name',
                    'datetime',
                    'lab_id',
                    'ph_value',
                    # after mixing
                    'measured_volume',
                    'mass',
                    'density',
                    # before mixing
                    'calculated_volume',
                    'description',
                    'components',
                    'elemental_composition',
                    'solvents',
                    'solutes',
                ],
            ),
        ),
    )
    ph_value = Quantity(
        description='The pH value of the solution.',
        type=float,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=14,
        ),
    )
    density = Quantity(
        description="""
        After mixing: the density of the solution. Entered, or derived from `mass` and
        `measured_volume`, never from `calculated_volume`.
        """,
        type=float,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram / milliliter',
            minValue=0,
        ),
        unit='gram / milliliter',
    )
    mass = Quantity(
        description="""
        After mixing: the mass of the solution. Entered, or derived as the sum of the
        masses of all components if every component has a mass.
        """,
        type=float,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )
    calculated_volume = Quantity(
        description="""
        Before mixing: the sum of the volumes of the components as added. Not the
        volume of the solution, because volumes are not additive; see
        `measured_volume`.
        """,
        type=float,
        a_eln=ELNAnnotation(
            defaultDisplayUnit='milliliter',
        ),
        unit='liter',
    )
    measured_volume = Quantity(
        description="""
        After mixing: the volume of the solution an operator would measure. Entered as
        measured, or derived from `mass` and `density`. Used for `molarity` and
        `mass_concentration` of the components.
        """,
        type=float,
        aliases=['volume'],
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='milliliter',
            minValue=0,
        ),
        unit='liter',
    )
    components = SubSection(
        section_def=BaseSolutionComponent,
        description='The components of the solution',
        repeats=True,
    )
    solvents = SubSection(
        link='https://doi.org/10.1351/goldbook.S05751',
        section_def=SolutionComponent,
        description="""
        The term applied to the whole initial liquid phase containing the extractant.
        """,
        repeats=True,
    )
    solutes = SubSection(
        link='https://doi.org/10.1351/goldbook.S05744',
        section_def=SolutionComponent,
        description="""
        The minor component of a solution which is regarded as having been dissolved
        by the solvent.
        """,
        repeats=True,
    )
    solution_storage = SubSection(
        section_def=SolutionStorage,
        description="""
        The storage conditions of the solution.
        """,
    )

    @staticmethod
    def combine_components(component_list, logger: 'BoundLogger' = None) -> None:
        """
        Combine multiple `SolutionComponent` instances with the same PubChem CID number.
        Following properties are accumulated for combined components: mass, volume.
        If the mass or volume is not provided for a component, it is not combined.

        Args:
            component_list (list): A list of `SolutionComponent` instances.
            logger (BoundLogger): A structlog logger.
        """
        combined_components = {}
        unprocessed_components = []
        for component in component_list:
            if not component.pure_substance.pub_chem_cid:
                unprocessed_components.append(component.m_copy(deep=True))
                continue
            comparison_key = component.pure_substance.pub_chem_cid
            if comparison_key in combined_components:
                for prop in ['mass', 'volume', 'amount_of_substance']:
                    val1 = getattr(combined_components[comparison_key], prop, None)
                    val2 = getattr(component, prop, None)
                    if val1 and val2:
                        setattr(combined_components[comparison_key], prop, val1 + val2)
                    elif val1:
                        setattr(combined_components[comparison_key], prop, val1)
                    elif val2:
                        setattr(combined_components[comparison_key], prop, val2)
            else:
                combined_components[comparison_key] = component.m_copy(deep=True)

        combined_components = list(combined_components.values())
        combined_components.extend(unprocessed_components)

        return combined_components

    @relation('mass')
    def r1(self, solve_for):
        """m = Σ m_i"""
        match solve_for:
            case 'mass':
                return total(component.mass for component in self.components)

    @relation('mass', 'measured_volume', 'density')
    def r2(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case 'mass':
                return self.density * self.measured_volume
            case 'measured_volume':
                return self.mass / self.density
            case 'density':
                return self.mass / self.measured_volume

    def calculate_volume(self, logger: 'BoundLogger' = None) -> None:
        """
        Calculate the volume of the solution by adding the volumes of its components.

        Args:
            logger (BoundLogger): A structlog logger.
        """
        self.calculated_volume = ureg.Quantity(0, 'milliliter')
        for component in self.components:
            if not component.volume:
                if (
                    isinstance(component, SolutionComponent)
                    and component.component_role == 'Solvent'
                    and logger
                ):
                    logger.warning(
                        f'The volume of the solvent component "{component.name}" is '
                        'missing.'
                    )
                continue
            self.calculated_volume += component.volume

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:  # noqa: PLR0912, PLR0915
        """
        Derives the missing values of mass, `measured_volume` and density of the
        solution; entered values are never changed. Calculates the volume before
        mixing. Populates the solvents and solutes with the components based on the
        `component_role`. If a component doesn't have pure_substance section, it is
        skipped. In case of components that are solutions, the quantity of their
        solvents and solutes is scaled based on their quantity used. Combines the
        components with the same PubChem CID.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        entered = populated(self)
        self.solvents, self.solutes = [], []

        self.calculate_volume(logger)
        relations.derive_values(self, entered, logger)
        for number, component in enumerate(self.components, start=1):
            if component.mass is not None:
                continue
            consequences = []
            if isinstance(component, SolutionComponent):
                consequences.append(
                    f'it is not listed in {component.component_role.lower()}s'
                )
            if self.mass is None:
                consequences.append(f'the mass of "{self.name}" is not derived')
            if consequences:
                logger.warning(
                    f'The mass of component "{component.name or number}" is not '
                    f'known: {" and ".join(consequences)}.'
                )

        volume = self.calculated_volume
        if self.measured_volume:
            volume = self.measured_volume

        for component in self.components:
            if isinstance(component, SolutionComponent):
                if component.mass is None:
                    continue
                if not component.pure_substance:
                    logger.warning(
                        f'The component "{component.name}" has no pure_substance '
                        f'section: it is not listed in '
                        f'{component.component_role.lower()}s.'
                    )
                    continue
                component.calculate_molar_concentration(volume, logger)
                if component.component_role == 'Solvent':
                    self.solvents.append(component.m_copy(deep=True))
                elif component.component_role == 'Solute':
                    self.solutes.append(component.m_copy(deep=True))
            elif isinstance(component, SolutionComponentReference):
                # solvents and solutes of the referenced solution, scaled to the
                # part of it that is used
                if component.fraction_used is not None:
                    scaler = component.fraction_used
                    if component.system.solvents:
                        for solvent in component.system.solvents:
                            self.solvents.append(solvent.m_copy(deep=True))
                            if self.solvents[-1].volume:
                                self.solvents[-1].volume *= scaler
                            if self.solvents[-1].mass:
                                self.solvents[-1].mass *= scaler
                            if self.solvents[-1].amount_of_substance:
                                self.solvents[-1].amount_of_substance *= scaler
                    if component.system.solutes:
                        for solute in component.system.solutes:
                            self.solutes.append(solute.m_copy(deep=True))
                            if self.solutes[-1].volume:
                                self.solutes[-1].volume *= scaler
                            if self.solutes[-1].mass:
                                self.solutes[-1].mass *= scaler
                            if self.solutes[-1].amount_of_substance:
                                self.solutes[-1].amount_of_substance *= scaler

        unknown = [
            component.name
            for component in self.components
            if isinstance(component, SolutionComponentReference)
            and component.fraction_used is None
        ]
        if unknown:
            logger.warning(
                f'The part used of {", ".join(f"{name!r}" for name in unknown)} is '
                'not known: enter the mass or volume of the portion. Solvents and '
                'solutes of the solution are not derived.'
            )
            self.solvents, self.solutes = [], []

        self.solvents = self.combine_components(self.solvents, logger)
        self.solutes = self.combine_components(self.solutes, logger)

        for component in self.solvents:
            component.calculate_molar_concentration(volume, logger)
        for component in self.solutes:
            component.calculate_molar_concentration(volume, logger)

        # TODO check if the elemental_composition is adjusted based on the volume used
        # of the starter solutions
        self.elemental_composition = []
        super().normalize(archive, logger)


class SolutionReference(CompositeSystemReference):
    """
    A section used for referencing the Solution.
    """

    reference = Quantity(
        type=Solution,
        description='A reference to a NOMAD `Solution` entry.',
        a_eln=ELNAnnotation(
            component='ReferenceEditQuantity',
            label='Solution Reference',
        ),
    )


class SolutionComponentReference(SystemComponent, BaseSolutionComponent):
    """
    Section for referencing a solution that is being used as a component.
    """

    m_def = Section(
        description='A reference to the solution that is being used as a component.',
        a_eln=ELNAnnotation(
            properties=SectionProperties(
                order=[
                    'name',
                    'system',
                    'volume',
                    'mass',
                    'fraction_used',
                ],
                visible=Filter(
                    exclude=[
                        'mass_fraction',
                    ],
                ),
            ),
        ),
    )
    system = Quantity(
        type=Solution,  # Reference(System.m_def)
        description='A reference to the solution.',
        a_eln=dict(component='ReferenceEditQuantity'),
    )
    mass = Quantity(
        type=float,
        description="""
        The mass of the portion of the referenced solution that is used. Entered
        (weighed), or derived from its volume and the density of the referenced
        solution, or from `fraction_used` and the mass of the referenced solution.
        """,
        a_eln=ELNAnnotation(
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )
    fraction_used = Quantity(
        type=float,
        description="""
        The part of the referenced solution that is used, from 0 to 1. Derived from
        the mass of the portion and the mass of the referenced solution, or from the
        volume of the portion and the measured volume of the referenced solution
        (`measured_volume`; the volume before mixing, `calculated_volume`, is not
        used).

        Pouring or pipetting a solution into another vessel never transfers all of
        it: enter the measured mass or volume of the portion rather than 1. If the
        other components were added to the referenced solution in its own vessel,
        nothing is lost: enter 1.

        Without it, the solvents and solutes of the new solution are not derived.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )

    @relation('mass', 'volume')
    def r1(self, solve_for):
        """m = ρ · V (ρ: density of the referenced solution)"""
        match solve_for:
            case 'mass':
                return self.system.density * self.volume
            case 'volume':
                return self.mass / self.system.density

    @relation('mass', 'fraction_used')
    def r2(self, solve_for):
        """m = f · m_solution"""
        match solve_for:
            case 'mass':
                return self.fraction_used * self.system.mass
            case 'fraction_used':
                return (self.mass / self.system.mass).to('').magnitude

    @relation('volume', 'fraction_used')
    def r3(self, solve_for):
        """V = f · V_solution (V_solution: measured volume)"""
        match solve_for:
            case 'volume':
                return self.fraction_used * self.system.measured_volume
            case 'fraction_used':
                return (self.volume / self.system.measured_volume).to('').magnitude

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Takes the name of the referenced solution if none is given and derives the
        missing mass, volume and `fraction_used` from the referenced solution.
        Entered values are never changed.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        entered = populated(self)
        if self.system:
            if not self.name:
                self.name = self.system.name
            relations.derive_values(self, entered, logger)
            if self.fraction_used is not None and self.fraction_used > 1:
                logger.warning(
                    f'More of "{self.name}" is used than the solution contains.'
                )
        super().normalize(archive, logger)


class SolutionPreparationStep(ProcessStep):
    """
    Base section for steps of a solution preparation process.
    """


class MeasurementMethodology(ArchiveSection):
    """
    Base section for measurement methodology. This class can be extended to describe
    specific measurement methodologies, associated errors bounds, and instrument used.
    """

    instrument = SubSection(section_def=InstrumentReference)


class Pipetting(MeasurementMethodology):
    """
    Section for pipetting of liquids.
    """

    # TODO populate `pipette_volume` from the instrument
    pipette_volume = Quantity(
        type=float,
        description='The volume of the pipette used.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='milliliter',
            minValue=0,
        ),
        unit='liter',
    )


class Scaling(MeasurementMethodology):
    """
    Section for scaling or weighing substances.
    """

    # TODO populate `precision` from the instrument
    precision = Quantity(
        type=float,
        description='The precision of the weighing instrument.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )
    container_mass = Quantity(
        type=float,
        description='The mass of the container.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )
    gross_mass = Quantity(
        type=float,
        description='The mass of the material including the container.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='gram',
            minValue=0,
        ),
        unit='kilogram',
    )


class AddSolutionComponent(SolutionPreparationStep):
    """
    Section for adding a component to the solution.
    """

    m_def = Section(
        description='Step for adding a component to the solution.',
        a_eln=ELNAnnotation(
            properties=SectionProperties(
                order=[
                    'name',
                    'start_time',
                    'duration',
                    'comment',
                    'solution_component',
                ],
            ),
        ),
    )
    solution_component = SubSection(section_def=BaseSolutionComponent)
    measurement = SubSection(section_def=MeasurementMethodology)

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Normalize method for the `AddSolutionComponent` section. Sets the name of the
        step based on component name or component role.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        if self.solution_component and isinstance(
            self.solution_component, SolutionComponent
        ):
            if not self.name:
                if self.solution_component.name:
                    self.name = f'Add {self.solution_component.name}'
                else:
                    self.name = f'Add {self.solution_component.component_role}'
        elif (
            self.solution_component
            and isinstance(self.solution_component, SolutionComponentReference)
            and self.solution_component.system
        ):
            solution = self.solution_component.system
            if not self.name:
                if solution.name:
                    self.name = f'Add {solution.name}'
                else:
                    self.name = 'Add Solution'

        super().normalize(archive, logger)


class Agitation(SolutionPreparationStep):
    """
    Section for agitation or mixing step.
    """

    m_def = Section(
        description='Generic agitation or mixing step for solution preparation.',
    )
    temperature = Quantity(
        type=float,
        description='The temperature of the mixing process.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='celsius',
        ),
        unit='kelvin',
    )
    container_type = Quantity(
        type=str,
        description='The type of container used for mixing.',
        a_eln=ELNAnnotation(
            component='StringEditQuantity',
        ),
    )

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Normalize method for the `Agitation` section. Sets the name of the step.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        if not self.name:
            self.name = self.__class__.__name__
        super().normalize(archive, logger)


class Sonication(Agitation):
    """
    Section for sonication step.
    """

    m_def = Section(
        description='Sonication step for solution preparation.',
    )
    frequency = Quantity(
        type=float,
        description='The frequency of the sonication instrument.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='Hz',
        ),
        unit='Hz',
    )


class MechanicalStirring(Agitation):
    """
    Section for mechanical stirring step.
    """

    m_def = Section(
        description='Mechanical stirring step for solution preparation.',
    )
    rotation_speed = Quantity(
        type=float,
        description='The rotation speed of the stirrer.',
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='rpm',
        ),
        unit='rpm',
    )


class SolutionPreparation(Process, EntryData):
    """
    Section for solution preparation. This section can be used to describe the steps
    involved in preparing a solution and create a `Solution` entry based on them.
    """

    # TODO populate the instruments section based on the steps.methodology.instrument
    m_def = Section(
        categories=[SolutionCategory],
        description='Section for describing steps of solution preparation.',
        a_eln=ELNAnnotation(
            properties=SectionProperties(
                visible=Filter(
                    exclude=[
                        'method',
                        'samples',
                    ],
                ),
                order=[
                    'name',
                    'solution_name',
                    'datetime',
                    'end_time',
                    'lab_id',
                    'location',
                    'description',
                    'steps',
                    'solution',
                    'instruments',
                ],
            ),
        ),
    )
    solution_name = Quantity(
        type=str,
        description='The name of the solution.',
        a_eln=ELNAnnotation(
            component='StringEditQuantity',
        ),
    )
    solution = SubSection(
        section_def=SolutionReference,
    )
    steps = SubSection(
        section_def=SolutionPreparationStep,
        description="""
        Ordered list of steps of the solution preparation process.
        """,
        repeats=True,
    )

    def create_solution_entry(
        self, solution: 'Solution', archive: 'EntryArchive', logger: 'BoundLogger'
    ) -> str:
        """
        Create an entry using the solution section and return the reference to it.

        Args:
            solution (Solution): The solution section.
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.

        Returns:
            str: The reference to the solution entry.
        """
        from nomad.datamodel import EntryArchive

        if self.solution_name:
            solution_file_name = (
                f'{self.solution_name.lower().replace(" ", "_")}.archive.json'
            )
        else:
            solution_file_name = create_unique_filename(
                archive=archive, prefix='unnamed_solution'
            )
            self.solution_name = solution_file_name.split('.')[0].replace('_', ' ')
        solution_entry = EntryArchive(data=solution, m_context=archive.m_context)
        solution_reference = create_archive(
            entry_dict=solution_entry.m_to_dict(with_root_def=True),
            context=archive.m_context,
            filename=solution_file_name,
            file_type='json',
            logger=logger,
            overwrite=True,
        )

        return solution_reference

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Normalize method for the `SolutionPreparation` section. Sets the solution name,
        creates a `Solution` section, and adds the solution components to it. Then,
        creates an entry for the solution and adds a reference to it.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        super().normalize(archive, logger)

        if not any(isinstance(s, AddSolutionComponent) for s in self.steps):
            return

        # prepare the solution
        components = [
            step.solution_component.m_copy(deep=True)
            for step in self.steps
            if isinstance(step, AddSolutionComponent)
        ]
        if not components:
            return
        solution = Solution(
            name=self.solution_name,
            components=components,
        )
        solution.normalize(archive, logger)
        if not self.solution:
            self.solution = SolutionReference()
        self.solution.reference = self.create_solution_entry(solution, archive, logger)


m_package.__init_metainfo__()
