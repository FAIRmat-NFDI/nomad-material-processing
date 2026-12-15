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
    NotApplicable,
    populated,
    relation,
)
from nomad_material_processing.solution.utils import (
    create_archive,
    create_unique_filename,
    inverse_of_fraction,
)
from nomad_material_processing.utils import (
    components_left_out_of_mass_up_to_v1_0_7,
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

# Versions up to 1.0.7 converted between mass and amount of substance with the exact
# mass (most abundant isotopes), not the molar mass (natural abundance). The two
# differ by up to about 2 % (Zn, Mo); within this tolerance, saved pairs still agree.
MOLAR_MASS_RTOL = 3e-2

# The values of a component that refer to the solution it is in. They are the
# component's contribution: for a substance that several components bring, e.g. water
# added directly and with a stock solution, the value of the substance is their sum.
VALUES_IN_SOLUTION = [
    'molarity',
    'mass_concentration',
    'molality',
    'amount_per_solvent_volume',
    'mole_fraction',
    'mass_fraction',
    'volume_fraction',
    'solvent_volume_fraction',
    'solute_mole_fraction',
]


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
        Deprecated: no longer filled; saved values of existing entries are kept. It was
        the amount of substance of the component divided by `measured_volume` of the
        solution, else by `calculated_volume` (the sum of the volumes of the components
        before mixing). See `molarity` for the amount per volume of the final solution
        and `amount_per_solvent_volume` for the amount per volume of the solvents.
        """,
        a_eln=ELNAnnotation(
            defaultDisplayUnit='mol / liter',
        ),
        unit='mol / liter',
    )
    measured_concentration = Quantity(
        type=float,
        description="""
        Deprecated: no longer entered; enter `molarity` of the component instead. A
        saved value of an existing entry is kept and serves as the `molarity` of the
        component if that is empty. It was the concentration observed or measured
        with some characterization technique.
        """,
        a_eln=ELNAnnotation(
            defaultDisplayUnit='mol / liter',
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
    Base class for a components added to a solution. These components can bring
    multiple contributions to the solution (or a single one).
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

    def contributions(self) -> list['SolutionComponent']:
        """
        The pure substance contributions this component brings to the solution.
        """
        return []


class SolutionComponent(PureSubstanceComponent, BaseSolutionComponent):
    """
    A certain amount of a pure substance added to a solution and brings itself as a single
    contribution to the solution.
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
                    'amount_per_solvent_volume',
                    'volume_fraction',
                    'solvent_volume_fraction',
                    # invariant (before and after mixing)
                    'mass',
                    'molar_mass',
                    'amount_of_substance',
                    'molality',
                    'mole_fraction',
                    'solute_mole_fraction',
                    'mass_fraction',
                    # in the final solution
                    'molarity',
                    'mass_concentration',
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
        | Solvent       | The liquid that dissolves the other components, e.g. water or DMF. A solution can have several solvents. `molality` and `amount_per_solvent_volume` refer to the mass and volume of all solvents. |
        | Solute        | A substance dissolved in the solvents, e.g. a salt or a precursor. |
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
        Invariant (before and after mixing): the amount of substance of the component
        per mass of all solvents. Entered, or derived from `amount_of_substance` and
        the masses of the solvents.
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
        Before mixing: the amount of substance of the component per volume of all
        solvents as added. Not the same as `molarity`, which refers to the volume of
        the solution after mixing. Entered, or derived from `amount_of_substance` and
        the volumes of the solvents.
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
        all components are known. An entered fraction gives the amount of the component
        when the amounts of all others are known.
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
        are known. An entered fraction gives the mass of the component with the mass of
        the solution, e.g. 0.2 g of NaCl in 10 g of a 2 wt% solution, or when the
        masses of all others are known.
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
        Before mixing: the volume of the component divided by the sum of the volumes of
        all components as added. Only with volumes before mixing do the fractions sum
        to 1; the volume of the component divided by the volume of the solution is a
        different quantity, because volumes are not additive. Entered, or derived when
        the volumes of all components are known. An entered fraction gives the volume
        of the component when the volumes of all others are known.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )
    solvent_volume_fraction = Quantity(
        type=float,
        description="""
        Before mixing, for a solvent: its volume divided by the volume of all solvents
        as added, e.g. 0.8 and 0.2 for DMF:DMSO 4:1 (v/v). Entered, e.g. with
        `solvent_volume` of the solution to give the volume of each solvent, or
        derived from the volumes of the solvents. Enter the fraction of every solvent:
        a missing one is not taken as the rest of 1.
        """,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            minValue=0,
            maxValue=1,
        ),
    )
    solute_mole_fraction = Quantity(
        type=float,
        description="""
        Invariant (before and after mixing), for a solute: its amount of substance
        divided by the amount of all solutes, e.g. 0.5 each for PbI2:MAI 1:1.
        Entered, or derived from the amounts of the solutes. An entered fraction gives
        the amount of the solute when the amounts of all other solutes are known.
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

    @relation
    def r1(self, solve_for):
        """mass = density · volume"""
        match solve_for:
            case SolutionComponent.mass:
                return self.density * self.volume
            case SolutionComponent.volume:
                return self.mass / self.density
            case SolutionComponent.density:
                return self.mass / self.volume

    @relation(rtol=MOLAR_MASS_RTOL)
    def r2(self, solve_for):
        """amount_of_substance = mass / molar_mass"""
        match solve_for:
            case SolutionComponent.amount_of_substance:
                return self.mass / self.molar_mass
            case SolutionComponent.mass:
                return self.amount_of_substance * self.molar_mass

    @relation
    def r3(self, solve_for):
        """molarity = amount_of_substance / volume of the solution"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.molarity:
                return self.amount_of_substance / self.solution().measured_volume
            case SolutionComponent.amount_of_substance:
                return self.molarity * self.solution().measured_volume

    @relation
    def r4(self, solve_for):
        """mass_concentration = mass / volume of the solution"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.mass_concentration:
                return self.mass / self.solution().measured_volume
            case SolutionComponent.mass:
                return self.mass_concentration * self.solution().measured_volume

    @relation
    def r5(self, solve_for):
        """molality = amount_of_substance / Σ mass of the solvents"""
        # Defined for solutes: a solvent per mass or volume of the solvents has no
        # meaning.
        if not self.is_in_solution() or self.component_role == 'Solvent':
            raise NotApplicable
        match solve_for:
            case SolutionComponent.molality:
                return self.amount_of_substance / total(
                    c.mass for c in self.solution().solvent_contributions()
                )
            case SolutionComponent.amount_of_substance:
                return self.molality * total(
                    c.mass for c in self.solution().solvent_contributions()
                )

    @relation
    def r6(self, solve_for):
        """amount_per_solvent_volume = amount_of_substance / solvent_volume"""
        # Defined for solutes: a solvent per mass or volume of the solvents has no
        # meaning.
        if not self.is_in_solution() or self.component_role == 'Solvent':
            raise NotApplicable
        # `solvent_volume` is entered, or the sum of the solvent volumes (Solution.r4).
        match solve_for:
            case SolutionComponent.amount_per_solvent_volume:
                return self.amount_of_substance / self.solution().solvent_volume
            case SolutionComponent.amount_of_substance:
                return self.amount_per_solvent_volume * self.solution().solvent_volume

    @relation
    def r7(self, solve_for):
        """mole_fraction = amount_of_substance / Σ amount_of_substance"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.mole_fraction:
                return self.amount_of_substance / total(
                    c.amount_of_substance for c in self.solution().contributions()
                )
            case SolutionComponent.amount_of_substance:
                return inverse_of_fraction(
                    self.mole_fraction,
                    [
                        c.amount_of_substance
                        for c in self.solution().contributions_except(self)
                    ],
                )

    @relation
    def r8(self, solve_for):
        """mass_fraction = mass / Σ mass"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.mass_fraction:
                return self.mass / total(
                    c.mass for c in self.solution().contributions()
                )
            case SolutionComponent.mass:
                return inverse_of_fraction(
                    self.mass_fraction,
                    [c.mass for c in self.solution().contributions_except(self)],
                )

    @relation
    def r9(self, solve_for):
        """volume_fraction = volume / Σ volume (volumes before mixing)"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.volume_fraction:
                return self.volume / total(
                    c.volume for c in self.solution().contributions()
                )
            case SolutionComponent.volume:
                return inverse_of_fraction(
                    self.volume_fraction,
                    [c.volume for c in self.solution().contributions_except(self)],
                )

    @relation
    def r10(self, solve_for):
        """mass = mass_fraction · mass of the solution"""
        if not self.is_in_solution():
            raise NotApplicable
        match solve_for:
            case SolutionComponent.mass:
                return self.mass_fraction * self.solution().mass
            case SolutionComponent.mass_fraction:
                return self.mass / self.solution().mass

    @relation
    def r11(self, solve_for):
        """solvent_volume_fraction = volume / Σ volume of the solvents"""
        if not self.is_in_solution() or self.component_role != 'Solvent':
            raise NotApplicable
        others = [c for c in self.solution().solvent_contributions() if c is not self]
        match solve_for:
            case SolutionComponent.solvent_volume_fraction:
                return self.volume / total(
                    c.volume for c in self.solution().solvent_contributions()
                )
            case SolutionComponent.volume:
                return inverse_of_fraction(
                    self.solvent_volume_fraction, [c.volume for c in others]
                )

    @relation
    def r12(self, solve_for):
        """volume = solvent_volume_fraction · solvent_volume of the solution"""
        if not self.is_in_solution() or self.component_role != 'Solvent':
            raise NotApplicable
        match solve_for:
            case SolutionComponent.volume:
                return self.solvent_volume_fraction * self.solution().solvent_volume
            case SolutionComponent.solvent_volume_fraction:
                return self.volume / self.solution().solvent_volume

    @relation
    def r13(self, solve_for):
        """solute_mole_fraction = amount_of_substance / Σ amount of the solutes"""
        if not self.is_in_solution() or self.component_role != 'Solute':
            raise NotApplicable
        others = [c for c in self.solution().solute_contributions() if c is not self]
        match solve_for:
            case SolutionComponent.solute_mole_fraction:
                return self.amount_of_substance / total(
                    c.amount_of_substance
                    for c in self.solution().solute_contributions()
                )
            case SolutionComponent.amount_of_substance:
                return inverse_of_fraction(
                    self.solute_mole_fraction,
                    [c.amount_of_substance for c in others],
                )

    def contributions(self) -> list['SolutionComponent']:
        """
        A pure component is one substance, so it is its own contribution: the
        relations derive its values in the solution on the component itself.
        """
        return [self]

    def solution(self) -> 'Solution | None':
        """
        The solution this section is in.
        """
        section = self.m_parent
        while section is not None and not isinstance(section, Solution):
            section = section.m_parent
        return section

    def is_in_solution(self) -> bool:
        """Whether this section is part of a solution (see `solution`)."""
        return self.solution() is not None

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Looks up the substance in PubChem if only its name is given and derives the
        missing values from the relations; in a solution, the solution derives them.
        A saved `measured_concentration` serves as `molarity` if that is empty.
        Entered values are never changed.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        entered = populated(self)
        if self.substance_name and self.pure_substance is None:
            self.pure_substance = PubChemPureSubstanceSection(name=self.substance_name)
            self.pure_substance.normalize(archive, logger)
        if self.molar_mass is None and self.pure_substance is not None:
            self.molar_mass = molar_mass_of(self.pure_substance, logger)
        if self.molarity is None and self.molar_concentration is not None:
            self.molarity = self.molar_concentration.measured_concentration
        # In a solution, some values need the other components, e.g. fractions, so the
        # solution is responsible for deriving the values of all of them together.
        if not self.is_in_solution():
            relations.derive_values(
                self, entered, logger, log_events=LOGGED_RELATION_EVENTS
            )
        if self.molar_mass is None and self.mass and not self.amount_of_substance:
            logger.warning(
                f'The amount of substance of "{self.name}" is not derived: enter '
                'its molar mass, or a substance name that PubChem finds.'
            )
        super().normalize(archive, logger)


class Solution(CompositeSystem, EntryData):
    """
    A liquid solution. A solution is described on three levels:

    1. Components (`components`): what was added, as entered. A component is not
       necessarily one substance: a `SolutionComponentReference` is a portion of
       another solution and brings all of its solvents and solutes.
    2. Contributions (`contributions()`): one `SolutionComponent` per substance that
       a component brings. A pure component is its own contribution; a portion of a
       stock solution brings one contribution per solvent and solute in it, with its
       mass, volume and amount scaled to the part used. Contributions are not yet merged.
       However, the values in the solution (concentrations, fractions) of each contribution
       refer to the whole new solution (its volume, the sums over all
       contributions).
    3. Substances (`solvents`, `solutes`): the contributions merged per PubChem
       compound and role, with the summed values: the total of each substance in
       the solution.

    For example, 1 L of solution from 0.1 mol NaCl, water and 0.5 L of a 1 M NaCl
    stock has two NaCl contributions, with molarity 0.1 M (the NaCl component) and
    0.5 M (from the stock), and one NaCl solute with 0.6 M.
    """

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
                    'solvent_volume',
                    'description',
                    'components',
                    'elemental_composition',
                    'solvents',
                    'solutes',
                ],
                # Derived by `normalize`, which overwrites anything entered there.
                editable=Filter(
                    exclude=['elemental_composition', 'solvents', 'solutes']
                ),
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
        Invariant (before and after mixing): the mass of the solution. Entered, or
        derived as the sum of the masses of all components if every component has a
        mass.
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
    solvent_volume = Quantity(
        description="""
        Before mixing: the sum of the volumes of the solvents as added, e.g. 1 mL of
        DMF:DMSO 4:1. Entered, then with `solvent_volume_fraction` of each solvent it
        gives their volumes, or derived from the volumes of the solvents.
        """,
        type=float,
        a_eln=ELNAnnotation(
            component='NumberEditQuantity',
            defaultDisplayUnit='milliliter',
            minValue=0,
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
        description="""
        What was added to the solution, as entered: pure substances, and portions of
        other solutions. A component is not necessarily one substance: a portion of a
        stock solution brings all of its solvents and solutes, which are listed in the
        portion's `substances`. Concentrations and fractions are therefore computed
        per substance brought, and `solvents` and `solutes` list the unique substances of
        this solution.
        """,
        repeats=True,
    )
    solvents = SubSection(
        link='https://doi.org/10.1351/goldbook.S05746',
        section_def=SolutionComponent,
        description="""
        Derived, not entered: enter solvents under `components`. One entry per
        substance with the role solvent, merged from all components that bring it,
        e.g. water added directly and water from a stock solution, with the summed
        values. Solvents are the liquids that dissolve the other components, e.g.
        water or DMF; their total mass and volume are the reference for `molality`
        and `amount_per_solvent_volume` of the solutes.
        """,
        repeats=True,
    )
    solutes = SubSection(
        link='https://doi.org/10.1351/goldbook.S05744',
        section_def=SolutionComponent,
        description="""
        Derived, not entered: enter solutes under `components`. One entry per
        substance with the role solute, merged from all components that bring it,
        with the summed values. Solutes are the substances dissolved in the
        solvents, e.g. a salt or a precursor.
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
        """mass = Σ mass of the components"""
        match solve_for:
            case Solution.mass:
                return total(component.mass for component in self.components)

    @relation
    def r2(self, solve_for):
        """mass = density · measured_volume"""
        match solve_for:
            case Solution.mass:
                return self.density * self.measured_volume
            case Solution.measured_volume:
                return self.mass / self.density
            case Solution.density:
                return self.mass / self.measured_volume

    @relation
    def r3(self, solve_for):
        """calculated_volume = Σ volume of the components"""
        match solve_for:
            case Solution.calculated_volume:
                return total(component.volume for component in self.components)

    @relation
    def r4(self, solve_for):
        """solvent_volume = Σ volume of the solvents"""
        match solve_for:
            case Solution.solvent_volume:
                return total(c.volume for c in self.solvent_contributions())

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Derives the missing values of the solution and of all contributions of its
        components, in one call of `relations.derive_values`, then merges the
        contributions into `solvents` and `solutes`
        (`merge_contributions_of_every_substance`). Entered values are never changed.
        NOMAD normalizes the components first: each `SolutionComponent` has its
        PubChem data and molar mass, and each `SolutionComponentReference` its part
        used and `substances`.

        Args:
            archive (EntryArchive): A NOMAD archive.
            logger (BoundLogger): A structlog logger.
        """
        self.remove_partial_mass_saved_up_to_v1_0_7(logger)
        # Never entered, but saved: cleared so that it is derived again from the
        # current component volumes instead of being kept as an entered value.
        self.calculated_volume = None
        # What was entered, before anything is derived: only these values are kept
        # when entered values do not agree.
        entered = populated(self)

        # The totals of the solution and the values of every contribution in it feed
        # each other, e.g. an entered concentration gives a component its mass, which
        # completes the mass of the solution; so they are derived together. A portion
        # whose part used is not known brings nothing yet, but the other components
        # are still derived, e.g. their molarity.
        contributions = [
            contribution
            for component in self.components
            for contribution in component.contributions()
        ]
        relations.derive_values(
            [self, *contributions],
            [entered, *(populated(contribution) for contribution in contributions)],
            logger,
            log_events=LOGGED_RELATION_EVENTS,
        )
        if self.mass is None:
            for number, component in enumerate(self.components, start=1):
                if component.mass is None:
                    logger.warning(
                        f'The mass of component "{component.name or number}" is not '
                        f'known: the mass of "{self.name}" is not derived.'
                    )

        self.merge_contributions_of_every_substance(logger)

        # Derived again by `CompositeSystem.normalize`, which fills it only when empty.
        self.elemental_composition = []
        super().normalize(archive, logger)

    def remove_partial_mass_saved_up_to_v1_0_7(self, logger: 'BoundLogger') -> None:
        """
        Removes a mass and density that versions up to 1.0.7 saved without some
        components (see `components_left_out_of_mass_up_to_v1_0_7`), so that both are
        derived again from complete data or stay empty.
        """
        left_out = components_left_out_of_mass_up_to_v1_0_7(self)
        if not left_out:
            return
        self.mass = None
        self.density = None
        logger.info(
            f'The mass and density of "{self.name}" saved by version 1.0.7 or earlier '
            f'left out {", ".join(left_out)}: removed, and derived again where the '
            'components allow it.'
        )

    def contributions(self) -> list[SolutionComponent]:
        """
        The contributions of all components, i.e. every substance brought: each pure
        component, and each substance of a portion of another solution (see
        `BaseSolutionComponent.contributions`). The relations of the components take
        their sums from here. Not computable while the part used of a portion is not
        known: the sums would miss its substances.
        """
        if self.parts_not_known():
            raise NotApplicable
        return [
            contribution
            for component in self.components
            for contribution in component.contributions()
        ]

    def contributions_except(
        self, contribution: SolutionComponent
    ) -> list[SolutionComponent]:
        """All contributions but `contribution`, e.g. for 1 - Σ of the others."""
        return [c for c in self.contributions() if c is not contribution]

    def solvent_contributions(self) -> list[SolutionComponent]:
        """The contributions of solvents, e.g. for Σ mass of the solvents."""
        return [c for c in self.contributions() if c.component_role == 'Solvent']

    def solute_contributions(self) -> list[SolutionComponent]:
        """The contributions of solutes, e.g. for Σ amount of the solutes."""
        return [c for c in self.contributions() if c.component_role == 'Solute']

    def parts_not_known(self) -> list[str]:
        """The names of the referenced solutions whose part used is not known."""
        return [
            component.name
            for component in self.components
            if isinstance(component, SolutionComponentReference)
            and component.fraction_used is None
        ]

    def merge_contributions_of_every_substance(
        self, logger: 'BoundLogger | None'
    ) -> None:
        """
        Merges the contributions into the substances of the solution: contributions
        with the same role and PubChem compound become one entry (`sum_of`), e.g.
        water added directly and water from a stock solution. The role decides the
        list: solvents in `solvents`, everything else in `solutes`. A contribution of
        a portion keeps the role it has in the referenced solution. A contribution
        without PubChem CID is listed on its own. Both lists stay empty while the part
        used of a portion is not known.
        """
        unknown = self.parts_not_known()
        if unknown:
            self.solvents, self.solutes = [], []
            if logger:
                logger.warning(
                    f'The part used of {", ".join(f"{name!r}" for name in unknown)} '
                    'is not known: enter the mass or volume of the portion. Solvents '
                    'and solutes of the solution are not derived.'
                )
            return
        by_substance = {}
        for contribution in self.contributions():
            cid = pub_chem_cid(contribution)
            key = (contribution.component_role, cid if cid else id(contribution))
            by_substance.setdefault(key, []).append(contribution)
        substances = [self.sum_of(group) for group in by_substance.values()]
        self.solvents = [s for s in substances if s.component_role == 'Solvent']
        self.solutes = [s for s in substances if s.component_role != 'Solvent']

    @staticmethod
    def sum_of(contributions: list[SolutionComponent]) -> SolutionComponent:
        """
        One substance from its contributions: a copy of the first, with the sums of
        the mass, volume, amount and the values in the solution. A sum stays empty if
        a term is missing.
        """
        substance = contributions[0].m_copy(deep=True)
        if len(contributions) > 1:
            for name in ['mass', 'volume', 'amount_of_substance', *VALUES_IN_SOLUTION]:
                try:
                    value = total(getattr(c, name) for c in contributions)
                except TypeError:
                    value = None
                setattr(substance, name, value)
            substance.molar_concentration = None
        return substance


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
    `fraction_used`. The referenced solution stays one component: its solvents and
    solutes are listed in `substances`, each with its share and its contribution to
    this solution, and are counted with the other components in `solvents` and
    `solutes` of this solution.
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

    substances = SubSection(
        section_def=SolutionComponent,
        description="""
        Derived: the solvents and solutes of the referenced solution in the part used,
        e.g. 2 g of sodium chloride from a fifth of a stock solution with 10 g. Each
        has its share (mass, volume, amount of substance) and its contribution to the
        concentrations and fractions of this solution. Empty while `fraction_used` is
        not known.
        """,
        repeats=True,
    )

    @relation
    def r1(self, solve_for):
        """mass = density of the referenced solution · volume"""
        match solve_for:
            case SolutionComponentReference.mass:
                return self.system.density * self.volume
            case SolutionComponentReference.volume:
                return self.mass / self.system.density

    @relation
    def r2(self, solve_for):
        """mass = fraction_used · mass of the referenced solution"""
        match solve_for:
            case SolutionComponentReference.mass:
                return self.fraction_used * self.system.mass
            case SolutionComponentReference.fraction_used:
                return self.mass / self.system.mass

    def contributions(self) -> list[SolutionComponent]:
        """
        A portion is not one substance: it contributes each solvent and solute of the
        referenced solution, as the scaled copies in `substances`, so that the
        relations derive their values in this solution on these copies. None while
        the part used is not known.
        """
        return list(self.substances)

    def substances_brought(self) -> list[SolutionComponent]:
        """
        Copies of the solvents and solutes of the referenced solution, scaled to the
        part used; empty if that part is not known. Their values in the referenced
        solution, e.g. its molarity, are left out: in this solution they are derived
        anew.
        """
        if self.fraction_used is None:
            return []
        copies = []
        for substance in self.system.solvents + self.system.solutes:
            copy = substance.m_copy(deep=True)
            for name in ['mass', 'volume', 'amount_of_substance']:
                value = getattr(copy, name)
                if value is not None:
                    setattr(copy, name, value * self.fraction_used)
            for name in VALUES_IN_SOLUTION:
                setattr(copy, name, None)
            copy.molar_concentration = None
            copies.append(copy)
        return copies

    def normalize(self, archive: 'EntryArchive', logger: 'BoundLogger') -> None:
        """
        Takes the name of the referenced solution if none is given, derives the
        missing mass, volume and `fraction_used` from the referenced solution, and
        lists the substances of the part used in `substances`. Entered values are never
        changed.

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
            self.substances = self.substances_brought()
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
