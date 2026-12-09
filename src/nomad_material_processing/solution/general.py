from collections import Counter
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

from nomad_material_processing import relations
from nomad_material_processing.relations import (
    NotComputable,
    derivable_quantities,
    populated,
    relation,
)
from nomad_material_processing.solution.utils import (
    create_archive,
    create_unique_filename,
)
from nomad_material_processing.utils import (
    RTOL,
    legacy_molar_mass_if_used_up_to_v1_0_7,
    molar_mass_of,
    pub_chem_cid,
    total,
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

# Of what relations do (see `relations.LOG_EVENTS`), only contradictions between
# entered values are logged.
LOGGED_RELATION_EVENTS = ['disagreement']

# Solutions are described with measured values: weighed masses, pipetted volumes,
# densities from the literature. Values that are measured independently agree only
# within the precision of these measurements. The default tolerance of relations is
# made for this; the check that fractions add up to 1 uses it as well.
MEASURED_RTOL = relations.DEFAULT_RTOL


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
    The molar concentration of a component in a solution. Deprecated: kept for
    existing entries; enter `molarity` of the component instead.
    """

    m_def = Section(
        description="""
        The molar concentration of a component in a solution. Deprecated: kept for
        existing entries; enter `molarity` of the component instead.
        """,
        deprecated='Enter `molarity` of the component instead.',
    )
    calculated_concentration = Quantity(
        type=float,
        description="""
        The amount of substance of the component divided by `measured_volume` of the
        solution, else by `calculated_volume` (the sum of the volumes of all components
        before mixing). Kept for existing entries; see `molarity` for the amount per
        volume of the final solution and `amount_per_solvent_volume` for the amount per
        volume of the solvents.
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
        Serves as the `molarity` of the component if that is not entered.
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
    A component added to the solution. Its values before mixing (mass, volume,
    density, amount) describe it as weighed or pipetted; its values in the final
    solution (concentrations, fractions) are derived by `Solution`. Entered values are
    never changed.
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
                    'mass_fraction',
                    'volume_fraction',
                ],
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
        Invariant (before and after mixing): the mass of the component as added,
        without the container. Entered, or derived from `volume` and `density`, or from
        `amount_of_substance` and the molar mass (see `molar_mass`), or from a
        concentration or fraction in the final solution. An entered value is never
        replaced.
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
        Invariant (before and after mixing): the amount of substance of the component
        as added. Entered, or derived from `mass` and the molar mass (see
        `molar_mass`), or from a concentration or fraction in the final solution.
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
        Invariant (before and after mixing): the molar mass of the substance, used to
        convert between `mass` and `amount_of_substance`. Entered, or taken from
        `pure_substance.molar_mass` (PubChem molecular weight, natural isotope
        abundance). If that is missing, `pure_substance.molecular_mass` (PubChem exact
        mass of the most abundant isotopes) times the Avogadro constant is used. An
        entered value is never replaced.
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
        Invariant (before and after mixing): the amount of substance of the component
        divided by the sum over all components. Entered, or derived when the amounts of
        all components are known.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )
    mass_fraction = Quantity(
        type=float,
        description="""
        Invariant (before and after mixing): the mass of the component divided by the
        sum over all components. Entered, or derived when the masses of all components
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
    molar_concentration = SubSection(
        section_def=MolarConcentration,
        description="""
        Deprecated: kept for existing entries; enter `molarity` instead.
        """,
        deprecated='Enter `molarity` instead.',
    )
    pure_substance = SubSection(section_def=PubChemPureSubstanceSection)

    @relation(group='component-dependent')
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case self.__class__.mass:
                return self.density * self.volume
            case self.__class__.volume:
                return self.mass / self.density
            case self.__class__.density:
                return self.mass / self.volume

    @relation(group='component-dependent')
    def r2(self, solve_for):
        """n = m / M"""
        match solve_for:
            case self.__class__.amount_of_substance:
                return self.mass / self.molar_mass
            case self.__class__.mass:
                return self.amount_of_substance * self.molar_mass

    @relation(group='context-dependent')
    def r3(self, solve_for):
        """c = n / V_solution"""
        match solve_for:
            case self.__class__.molarity:
                return self.amount_of_substance / self.m_parent.measured_volume
            case self.__class__.amount_of_substance:
                return self.molarity * self.m_parent.measured_volume

    @relation(group='context-dependent')
    def r4(self, solve_for):
        """γ = m / V_solution"""
        match solve_for:
            case self.__class__.mass_concentration:
                return self.mass / self.m_parent.measured_volume
            case self.__class__.mass:
                return self.mass_concentration * self.m_parent.measured_volume

    @relation(group='context-dependent')
    def r5(self, solve_for):
        """b = n / Σ m_solvents"""
        match solve_for:
            case self.__class__.molality:
                return self.amount_of_substance / total(
                    s.mass for s in self.m_parent.solvents
                )
            case self.__class__.amount_of_substance:
                return self.molality * total(s.mass for s in self.m_parent.solvents)

    @relation(group='context-dependent')
    def r6(self, solve_for):
        """n / Σ V_solvents"""
        match solve_for:
            case self.__class__.amount_per_solvent_volume:
                return self.amount_of_substance / total(
                    s.volume for s in self.m_parent.solvents
                )
            case self.__class__.amount_of_substance:
                return self.amount_per_solvent_volume * total(
                    s.volume for s in self.m_parent.solvents
                )

    @relation(group='context-dependent')
    def r7(self, solve_for):
        """x = n / Σ n"""
        match solve_for:
            case self.__class__.mole_fraction:
                return self.part_of_total('amount_of_substance')
            case self.__class__.amount_of_substance:
                return self.value_for_part(self.mole_fraction, 'amount_of_substance')

    @relation(group='context-dependent')
    def r8(self, solve_for):
        """w = m / Σ m"""
        match solve_for:
            case self.__class__.mass_fraction:
                return self.part_of_total('mass')
            case self.__class__.mass:
                return self.value_for_part(self.mass_fraction, 'mass')

    @relation(group='context-dependent')
    def r9(self, solve_for):
        """φ = V / Σ V (volumes before mixing)"""
        match solve_for:
            case self.__class__.volume_fraction:
                return self.part_of_total('volume')
            case self.__class__.volume:
                return self.value_for_part(self.volume_fraction, 'volume')

    def part_of_total(self, name: str) -> float:
        """The value of `name` divided by its sum over all solvents and solutes."""
        entries = self.m_parent.solvents + self.m_parent.solutes
        return (
            (getattr(self, name) / total(getattr(e, name) for e in entries))
            .to('')
            .magnitude
        )

    def value_for_part(self, part: float, name: str):
        """
        The value of `name` that is the fraction `part` of its sum over all solvents
        and solutes: part / (1 - part) times the sum over the others.
        """
        if part is not None and not 0 <= part < 1:
            raise NotComputable
        entries = self.m_parent.solvents + self.m_parent.solutes
        others = [getattr(e, name) for e in entries if e is not self]
        return part / (1 - part) * total(others)

    def substances_used(self) -> list['SolutionComponent']:
        """
        A copy of the component for `solvents` or `solutes`. An entered
        `measured_concentration` serves there as its `molarity`, if that is empty.
        """
        copy = self.m_copy(deep=True)
        if copy.molarity is None and copy.molar_concentration is not None:
            copy.molarity = copy.molar_concentration.measured_concentration
        return [copy]

    def clear_values_in_solution(self) -> None:
        """
        Unsets the values that refer to the solution the component is in, such as
        `molarity`, e.g. for a copy taken over into another solution.
        """
        for name in derivable_quantities(
            self, 'context-dependent'
        ) - derivable_quantities(self, 'component-dependent'):
            setattr(self, name, None)
        self.molar_concentration = None

    def calculate_molar_concentration(
        self, volume: Quantity, logger: 'BoundLogger' = None
    ) -> None:
        """
        Calculate the molar concentration of the component in a given volume of
        solution. Without a volume, nothing is calculated.

        Args:
            volume (Quantity): The volume of the solution.
            logger (BoundLogger): Not used; kept for existing callers.
        """
        if not volume:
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
        relations.derive_values(
            self,
            entered,
            logger,
            group='component-dependent',
            log_events=LOGGED_RELATION_EVENTS,
        )
        if self.molar_mass is None and self.mass and not self.amount_of_substance:
            logger.warning(
                f'Could not calculate moles of the "{self.name}" as molecular '
                'mass is missing.'
            )
        super().normalize(archive, logger)


class Solution(CompositeSystem, EntryData):
    """
    A liquid solution. Its mass, density and `measured_volume` describe it after
    mixing; `calculated_volume` is the sum of the component volumes before mixing.
    Entered values are never changed; a missing value is derived only if it follows
    exactly from the entered ones.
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

    @relation
    def r1(self, solve_for):
        """m = Σ m_i"""
        match solve_for:
            case self.__class__.mass:
                return total(component.mass for component in self.components)

    @relation
    def r2(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case self.__class__.mass:
                return self.density * self.measured_volume
            case self.__class__.measured_volume:
                return self.mass / self.density
            case self.__class__.density:
                return self.mass / self.measured_volume

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Derives the missing values of the solution and its components: the totals of
        the solution, the list of its substances (`solvents`, `solutes`) and their
        concentrations and fractions. Entered values are never changed.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        # What was entered, before anything is derived: only these values are kept
        # when entered values do not agree.
        entered = populated(self)
        entered_components = [populated(component) for component in self.components]

        # The steps feed each other: step 3 can give a component its mass, e.g. from
        # an entered concentration, and that mass completes the totals of step 1. So
        # they run in rounds until a round adds no value. (Each step applies its
        # relations until none can add a value; this loop does the same across the
        # steps.) Messages of earlier rounds can be premature, e.g. about a mass that
        # a later round derives, so only a last round, which adds nothing, logs.
        last_round = False
        while True:
            known = [populated(section) for section in [self, *self.components]]
            round_logger = logger if last_round else None

            # 1. Totals of the solution (mass, density, volume): concentrations need
            #    the volume of the solution, fractions the sums over its substances.
            self.derive_totals(entered, round_logger)
            # 2. One entry per substance in `solvents` and `solutes`: concentrations
            #    are values of a substance, which may come from several components,
            #    e.g. water added directly and with a stock solution.
            sources = self.list_substances(round_logger)
            # 3. Concentrations and fractions of each substance, and what they give
            #    the components they come from.
            self.derive_values_in_solution(sources, entered_components, round_logger)

            if last_round:
                break
            last_round = known == [
                populated(section) for section in [self, *self.components]
            ]

        # TODO check if the elemental_composition is adjusted based on the volume used
        # of the starter solutions
        self.elemental_composition = []
        super().normalize(archive, logger)

    def derive_totals(self, entered: set[str], logger: 'BoundLogger | None') -> None:
        """
        Step 1: the volume before mixing, and mass, density and `measured_volume` of
        the solution from its relations.
        """
        self.calculate_volume(logger)
        relations.derive_values(
            self, entered, logger, log_events=LOGGED_RELATION_EVENTS
        )
        if logger and self.mass is None:
            for number, component in enumerate(self.components, start=1):
                if component.mass is None:
                    logger.warning(
                        f'The mass of component "{component.name or number}" is not '
                        f'known: the mass of "{self.name}" is not derived.'
                    )

    def list_substances(self, logger: 'BoundLogger | None') -> Counter:
        """
        Step 2: fills `solvents` and `solutes` with every component, and with the
        solvents and solutes of each referenced solution scaled to the part used; if
        that part is not known for one of them, both lists stay empty. Entries of the
        same PubChem compound are combined.

        Returns:
            Counter: The number of sources of each PubChem CID before combining.
        """
        self.solvents, self.solutes = [], []
        for component in self.components:
            for entry in component.substances_used():
                if entry.component_role == 'Solvent':
                    self.solvents.append(entry)
                else:
                    self.solutes.append(entry)

        unknown = [
            component.name
            for component in self.components
            if isinstance(component, SolutionComponentReference)
            and component.fraction_used is None
        ]
        if unknown:
            self.solvents, self.solutes = [], []
            if logger:
                logger.warning(
                    f'The part used of {", ".join(f"{name!r}" for name in unknown)} '
                    'is not known: enter the mass or volume of the portion. Solvents '
                    'and solutes of the solution are not derived.'
                )

        sources = Counter(pub_chem_cid(entry) for entry in self.solvents + self.solutes)
        self.solvents = self.combine_components(self.solvents)
        self.solutes = self.combine_components(self.solutes)
        return sources

    def derive_values_in_solution(
        self,
        sources: Counter,
        entered_components: list[set[str]],
        logger: 'BoundLogger | None',
    ) -> None:
        """
        Step 3: the concentrations and fractions of the solvents and solutes, from the
        relations of the group 'context-dependent'. They, and the amount, mass and
        volume they give, are copied to the component an entry comes from, where they
        are empty there, and the component derives its other values from them. An entry
        with several sources (see `list_substances`), e.g. water added directly and
        from a referenced solution, is left out: its values do not belong to one
        component.
        """
        entries = self.solvents + self.solutes
        legacy_volume = self.measured_volume or self.calculated_volume
        for section in [*self.components, *entries]:
            if isinstance(section, SolutionComponent):
                section.calculate_molar_concentration(legacy_volume)

        entered_in_solution = [populated(entry) for entry in entries]
        self.close_fractions(logger)
        relations.derive_values(
            entries,
            entered_in_solution,
            logger,
            group='context-dependent',
            log_events=LOGGED_RELATION_EVENTS,
        )

        by_cid = {pub_chem_cid(entry): entry for entry in entries}
        for component, entered in zip(self.components, entered_components):
            cid = pub_chem_cid(component)
            if cid is None or sources[cid] != 1:
                continue
            for name in derivable_quantities(component, 'context-dependent'):
                if getattr(component, name) is None:
                    setattr(component, name, getattr(by_cid[cid], name))
            relations.derive_values(component, entered, group='component-dependent')

    def calculate_volume(self, logger: 'BoundLogger' = None) -> None:
        """
        Sets `calculated_volume` to the sum of the volumes of all components before
        mixing, if every component has a volume. Warns about a solvent without volume.

        Args:
            logger (BoundLogger): A structlog logger.
        """
        for component in self.components:
            is_solvent = getattr(component, 'component_role', None) == 'Solvent'
            if logger and is_solvent and component.volume is None:
                logger.warning(
                    f'The volume of the solvent component "{component.name}" is '
                    'missing.'
                )
        try:
            self.calculated_volume = total(
                component.volume for component in self.components
            )
        except TypeError:
            self.calculated_volume = None

    @staticmethod
    def combine_components(
        component_list: list[SolutionComponent], logger: 'BoundLogger' = None
    ) -> list[SolutionComponent]:
        """
        Combines the entries of the same PubChem compound into one, so that `solvents`
        and `solutes` list each substance once, with its totals in the solution. A
        substance can enter a solution more than once: added twice as a component,
        added directly and with a stock solution (e.g. water to dilute salt water), or
        with two stock solutions that both contain it.

        Mass, volume and amount of substance are summed; a sum is left empty if a term
        is missing. Values that refer to the solution, such as `molarity`, are unset
        on a combined entry, as they belonged to one share only. Entries without
        PubChem CID cannot be matched and are kept as they are.

        Args:
            component_list (list): A list of `SolutionComponent` instances.
            logger (BoundLogger): Not used; kept for existing callers.
        """
        combined, without_cid = {}, []
        for component in component_list:
            cid = pub_chem_cid(component)
            if cid is None:
                without_cid.append(component.m_copy(deep=True))
            elif cid not in combined:
                combined[cid] = component.m_copy(deep=True)
            else:
                entry = combined[cid]
                for name in ['mass', 'volume', 'amount_of_substance']:
                    try:
                        value = total([getattr(entry, name), getattr(component, name)])
                    except TypeError:
                        value = None
                    setattr(entry, name, value)
                entry.clear_values_in_solution()
        return [*combined.values(), *without_cid]

    def close_fractions(self, logger: 'BoundLogger | None') -> None:
        """
        Mole, mass and volume fractions each add up to 1 over the solvents and solutes.
        If one fraction of a kind is missing, it is set to 1 minus the others. A warning
        is logged if entered fractions do not add up to 1 within `MEASURED_RTOL`, or if
        one is missing and the others exceed 1.
        """
        entries = self.solvents + self.solutes
        for name in ['mole_fraction', 'mass_fraction', 'volume_fraction']:
            missing = [entry for entry in entries if getattr(entry, name) is None]
            known = sum(
                getattr(entry, name) for entry in entries if entry not in missing
            )
            if len(missing) == 1 and known <= 1:
                setattr(missing[0], name, 1 - known)
            elif logger and (
                # All entered: they agree within the precision of measurements.
                # One missing: it cannot be derived if the others exceed 1.
                (not missing and abs(known - 1) > MEASURED_RTOL)
                or (missing and known > 1 + RTOL)
            ):
                logger.warning(
                    f'The entered {name.replace("_", " ")}s of "{self.name}" add up '
                    f'to {known:.4g}, not 1.'
                )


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
    A portion of another solution used as a component, given by its mass, volume or
    `fraction_used`.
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
        the mass of the portion and the mass of the referenced solution. A volume of
        the portion is converted to its mass with the density of the referenced
        solution, which follows from its mass and `measured_volume` (the volume
        before mixing, `calculated_volume`, is not used).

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

    @relation
    def r1(self, solve_for):
        """m = ρ · V (ρ: density of the referenced solution)"""
        match solve_for:
            case self.__class__.mass:
                return self.system.density * self.volume
            case self.__class__.volume:
                return self.mass / self.system.density

    @relation
    def r2(self, solve_for):
        """m = f · m_solution"""
        match solve_for:
            case self.__class__.mass:
                return self.fraction_used * self.system.mass
            case self.__class__.fraction_used:
                return (self.mass / self.system.mass).to('').magnitude

    def substances_used(self) -> list[SolutionComponent]:
        """
        Copies of the solvents and solutes of the referenced solution, scaled to the
        part of it that is used; empty if that part is not known.
        """
        if self.fraction_used is None:
            return []
        copies = []
        for entry in self.system.solvents + self.system.solutes:
            copy = entry.m_copy(deep=True)
            for name in ['mass', 'volume', 'amount_of_substance']:
                value = getattr(copy, name)
                if value is not None:
                    setattr(copy, name, value * self.fraction_used)
            copy.clear_values_in_solution()
            copies.append(copy)
        return copies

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
            relations.derive_values(
                self, entered, logger, log_events=LOGGED_RELATION_EVENTS
            )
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
