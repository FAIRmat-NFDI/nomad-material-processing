# NOMAD Material Processing: a Community plugin

The NOMAD Material Processing Plugin contains schemas for different synthesis methods.
An overview of the package structure is shown below.

## Technical description

This section introduces some aspects of the Python package built for this plugin. Despite not being crucial for the understanding of the data model, they can help installing or developing it.

- It is structured according to the [src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/).
- It is a [regular Python package](https://docs.python.org/3/reference/import.html#regular-packages), i. e., the structure is defined by the presence of `__init__.py` files.
- The `__init__.py` files contain one or multiple [entry points](https://nomad-lab.eu/prod/v1/staging/docs/howto/plugins/plugins.html#plugin-entry-points). These are used to load a portion of the code within your NOMAD through a specific section in the `nomad.yaml` file. If this section is not specified, all the entry points are loaded by default.
- It is pip installable. The `project.toml` file defines what will be installed, the dependencies, further details. The **entry points** included are listed in this file.

```text
nomad-material-processing/
├── docs
├── pyproject.toml
├── README.md
├── src
│   └── nomad_material_processing
│       ├── __init__.py
│       ├── utils.py
│       ├── general.py
│       ├── vapor_deposition
│       │   ├── __init__.py
│       │   ├── general.py
│       │   ├── cvd
│       │   │   ├── __init__.py
│       │   │   ├── general.py
│       │   │   └── movpe.py
│       │   └── pvd
│       │       ├── __init__.py
│       │       ├── general.py
│       │       ├── mbe.py
│       │       ├── pld.py
│       │       ├── sputtering.py
│       │       └── thermal.py
│       └── solution
│           ├── __init__.py
│           ├── general.py
│           └── utils.py
└── tests
```

## Data model description

Each method is separated in a dedicated [module](https://docs.python.org/3/tutorial/modules.html), i. e., a python file.

### General

The `nomad_material_processing.general` module contains several general categories of classes:

- an abstract process class `SampleDeposition` that is inherited in the specific processes such as MOVPE, MBE, PLD, etc.
- `Substrate` and `CrystallineSubstrate` entities, the support used in `SampleDeposition` activities.
- `ThinFilm` entity, usually created during `SampleDeposition` activities.
- `ThinFilmStack` in case of processes producing multilayer samples. This class also contains a reference to the `Substrate`.
- `Geometry` and its [subclasses](../reference/references.md#subclass), defining the commonly found macroscopic shapes of a sample. It is a [subsection](../reference/references.md#subsection) composed within the `Substrate`. They include `Parallelepiped`, `SquareCuboid`, `RectangleCuboid`, `TruncatedCone`, `Cylinder`, `CylinderSector`, `IrregularParallelSurfaces`.
- `Miscut` another [subsection](../reference/references.md#subsection) of  `Substrate` to specify the miscut of the orientation of the surface in terms of angular deviation toward crystallographic directions.
- `CrystalProperties` and `ElectronicProperties`, found as [subsection](../reference/references.md#subsection) of sample entities that need these parameters.
- simple activities performed on samples: `Etching`, `Annealing`, `Cleaning`. They also include a `Recipe` that can be referenced inside to avoid repetition for routine tasks.
- `TimeSeries` a general class that shapes every kind of parameters logged along a time window. The quantities referring to the measured parameter are `value` and `time`. `set_value` and `set_time` can also be specified, as they usually differ from the measured ones. Several [subclasses](../reference/references.md#subclass) inheriting from this one can be found nested in the package.

### Vapor Deposition

The `nomad_material_processing.vapor_deposition.general` module contains classes describing
a general vapor deposition process. The master class in this module is `VaporDeposition`, inheriting from `SampleDeposition`.

The other classes found here are specifying the [subsections](../reference/references.md#subsection) found in the steps of the `VaporDeposition` process.
`VaporDepositionStep` contains three [subsections](../reference/references.md#subsection) allowing to describe the parameters usually recorded during an experiment:

- `VaporDepositionSource` the metadata on which kind of source will bring the raw material in the reaction chamber.
This class is in turn composed by three distinct elements, namely the `Component` material to be evaporated, the `EvaporationSource` that is the element that produces the vapor, and `MolarFlowRate` that is a time series recording the molar flux exiting the source. This is used as a list within the `VaporDepositionStep` because many sources can be present at the same time.
- `SampleParameter` this [subsection](../reference/references.md#subsection) hosts the references to the `ThinFilm` deposited and the `ThinFilmStack` or `Substrate` used as support of the deposition. This [subsection](../reference/references.md#subsection) is also used to record sample-specific parameters in the process, such as temperature, or growth rate. This is a list because many samples can be grown at the same time.
- `ChamberEnvironment` collects the metadata connected to the whole reaction chamber that cannot be linked to one single sample. It usually contains temperature or `GasFlow` [subsections](../reference/references.md#subsection).

These three [subsections](../reference/references.md#subsection) are the backbone of the `VaporDeposition` process and they are usually inherited whenever a specific experiment requires to extend them.

### Chemical Vapor Deposition

The `nomad_material_processing.vapor_deposition.cvd.general` module contains specifications of `VaporDepositionSource` and `TimeSeries` commonly adopted in CVD techniques:

Sources for CVD are inheriting from `CVDSource`, that is in turn a `VaporDepositionSource`.

- `BubblerSource` defines a bubbler commonly used in CVD for liquid precursors.
- `FlashSource` the vapor is generated by a `FlashEvaporator`.
- `MistSource` another kind of source adopted in CVD.
- `GasCylinderSource` a simple cylinder containing some gas phase precursor. In this case the `EvaporationSource` [subclass](../reference/references.md#subclass), called `GasCylinderEvaporator`, is not really evaporating as the precursor is already at the gas state.
- `GasLineSource` used for gaseous precursors that are provided through a stable installation sourcing gas from facilities external to the lab.

`TimeSeries` used in CVD are:

- `Rotation` specifies rotation frequency of the substrate holder in the chamber
- `PartialVaporPressure` as [subclass](../reference/references.md#subclass) of `Pressure`
- `PushPurgeGasFlow` contains two `VolumetricFlowRate` [subsections](../reference/references.md#subsection) that record the source and drain fluxes of the carries gas in the chamber.


### Metal-organic Vapor Phase Epitaxy (MOVPE)

The `nomad_material_processing.vapor_deposition.cvd.movpe` module contains classes
dedicated to the Metal-organic Vapor Phase Epitaxy (MOVPE) technique.

### Physical Vapor Deposition (PVD)
The `nomad_material_processing.vapor_deposition.pvd.general` module contains classes
describing a general Physical Vapor Deposition (PVD) process. This adopts the three
general concepts from the vapor deposition above (the chamber, the sources, and the
 substrates) and specializes them for various PVD techniques:

#### Pulsed Laser Deposition (PLD)
The `nomad_material_processing.vapor_deposition.pvd.pld` module adds a specialized laser
source with its corresponding parameters.

#### Sputtering
The `nomad_material_processing.vapor_deposition.pvd.sputtering` module adds a specialized
sputtering source with its corresponding parameters.

#### Thermal Evaporation
The `nomad_material_processing.vapor_deposition.pvd.thermal` module adds a specialized
thermal evaporation source with its corresponding parameters.

#### Molecular Beam Epitaxy (MBE)
The `nomad_material_processing.vapor_deposition.pvd.mbe` module uses the thermal evaporation
source and also adds a plasma source.


### Solutions

`nomad_material_processing.solution.general` provides
[`Solution`](#nomad_material_processing.solution.general.Solution) and
[`SolutionPreparation`](#nomad_material_processing.solution.general.SolutionPreparation)
entry sections which can be used to create NOMAD
[entries](https://nomad-lab.eu/prod/v1/docs/reference/glossary.html#entry).
It also contains other auxiliary sections supporting these entry section which
can be accessed in the
[metainfo browser](https://nomad-lab.eu/prod/v1/oasis/gui/analyze/metainfo/nomad_material_processing)
by searching for: `"nomad_material_processing.solution.general"`

#### Solution

`nomad_material_processing.solution.general.Solution` describes liquid solutions by extending the
[`CompositeSystem`](https://nomad-lab.eu/prod/v1/docs/howto/customization/base_sections.html#system) with quantities: _pH_, _mass_,
_calculated_volume_, _solvent_volume_, _measured_volume_, _density_, and the
sub-section _solution_storage_.

```py
class Solution(CompositeSystem, EntryData):
    ph_value: float
    mass: float
    calculated_volume: float
    solvent_volume: float
    measured_volume: float  # alias: volume
    density: float
    components: list[
        Union(
            SolutionComponent,
            SolutionPortion,
        )
    ]
    solution_storage: SolutionStorage
```

##### Entered and derived values

Whatever you enter is kept as entered. A missing value is derived only if it follows
exactly from the entered ones, through the relations listed below (numbered as in the
code, per section; see [Relations](relations.md) for how they work); otherwise it stays empty. Entered values are measured, so they count as agreeing with each other if
they differ by at most 1 %, for example a weighed mass and the density times a
pipetted volume. If they differ by more, all of them are kept, nothing is derived from
them, and a warning gives the relative difference.

Every quantity states in its description whether it holds _before mixing_ (as
weighed or pipetted, e.g. volumes and volume fractions), _after mixing_ (e.g. the
measured volume, the density of the solution and concentrations per volume of the
solution), or is _invariant_ (before and after mixing, e.g. masses, amounts of
substance and the fractions built from them, which mixing does not change). Volumes
are not additive:
_calculated_volume_ is the sum of the component volumes before mixing, derived anew
in every normalization and only if every component has a volume, entered or derived; _measured_volume_ is the volume of the solution.
Concentrations per volume of solution use _measured_volume_ only. It can be entered,
or derived from _mass_ and an entered _density_. The _mass_ of the solution is the sum
of the masses of all components, derived only if every component has a mass. The
solution and its components are derived together, so a mass that a component gets
from an entered concentration also gives the mass of the solution. Version 1.0.7 and
earlier summed the mass over the components that had one and saved it with a density
derived from it; such a mass and density, recognised by their saved values, are
removed with an info message and derived again where the components allow it.

| Relation of `Solution` | Equation |
| --- | --- |
| r1 | _mass_ = Σ _mass_ of all components |
| r2 | _mass_ = _density_ · _measured_volume_ |
| r3 | _calculated_volume_ = Σ _volume_ of all components |
| r4 | _solvent_volume_ = Σ _volume_ of the solvent contributions |
| r5 | _solvent_volume_ = _volume_ / _solvent_volume_fraction_ of a solvent |

!!! info
    NOMAD tells entered from derived values by what is stored in the raw file. The
    current NOMAD GUI stores only what you edit. The classic GUI also stores the
    derived values, which then count as entered: if you later change an input there,
    a value derived from it does not follow, and a warning reports the disagreement.

##### Components

The _components_ sub-section, inherited from `CompositeSystem` and re-defined, is used to describe
a list of components used in the solution. A component can either nest a
sub-section describing its composition, or be another `Solution` entry connected
via reference. These options are handled by `SolutionComponent` and
`SolutionPortion` sections respectively.

__`SolutionComponent`__ extends `PureSubstanceComponent`. The _pure_substance_
sub-section specifies the chemical compound and is looked up in PubChem from
_substance_name_.

```py
class SolutionComponent(PureSubstanceComponent):
    component_role: Enum('Solvent', 'Solute')
    # before mixing
    volume: float
    density: float
    amount_per_solvent_volume: float  # solutes only
    volume_fraction: float
    solvent_volume_fraction: float  # solvents only
    # invariant (before and after mixing)
    mass: float
    molar_mass: float
    amount_of_substance: float
    molality: float  # solutes only
    mole_fraction: float
    solute_mole_fraction: float  # solutes only
    mass_fraction: float
    # after mixing
    molarity: float
    mass_concentration: float
    molar_concentration: MolarConcentration  # deprecated
```

The values of the component itself are related by two relations:

| Relation of `SolutionComponent` | Equation |
| --- | --- |
| r1 | _mass_ = _density_ · _volume_ |
| r2 | _amount_of_substance_ = _mass_ / _molar_mass_ |

The molar mass is
entered, or taken from PubChem (molecular weight; if that is missing, the exact mass
times the Avogadro constant). r2 accepts differences up to 3 %: version 1.0.7 and
earlier converted with the exact mass, which differs from the molar mass by up to
about 2 %, so their saved masses and amounts still agree.

If PubChem does not find a substance, enter its molar mass: without it, mass and
amount of substance are not converted into each other. Without a formula, it adds
no elements to the elemental composition.

The concentrations and fractions are the component's **contribution** to the
solution: its own amount, mass or volume divided by the volume of the solution or the
sums over all contributions. They equal the values of its substance if no other
component brings the same substance. `Solution` derives them for all its components
together with its own relations, because they read each other:

| Relation of `SolutionComponent` | Equation |
| --- | --- |
| r3 | _molarity_ = _amount_of_substance_ / _measured_volume_ of the solution |
| r4 | _mass_concentration_ = _mass_ / _measured_volume_ of the solution |
| r5 | _molality_ = _amount_of_substance_ / Σ _mass_ of the solvent contributions; solutes only |
| r6 | _amount_per_solvent_volume_ = _amount_of_substance_ / _solvent_volume_ of the solution; solutes only |
| r7 | _mole_fraction_ = _amount_of_substance_ / Σ _amount_of_substance_ of all contributions |
| r8 | _mass_fraction_ = _mass_ / Σ _mass_ of all contributions |
| r9 | _volume_fraction_ = _volume_ / Σ _volume_ of all contributions (before mixing) |
| r10 | _mass_ = _mass_fraction_ · _mass_ of the solution |
| r11 | _solvent_volume_fraction_ = _volume_ / _solvent_volume_ of the solution; solvents only |
| r12 | _solute_mole_fraction_ = _amount_of_substance_ / Σ _amount_of_substance_ of the solute contributions; solutes only |

They work in both directions: an entered concentration gives the amount and, with the
molar mass, the mass of the component, for example 1 mol/L per solvent volume of
lead iodide in 1 mL of DMF gives 1 mmol and 461 mg. An entered fraction gives the
amount, mass or volume of its component when those of all other components are
known, and a mass fraction also with the mass of the solution, e.g. 0.2 g of NaCl in
10 g of a 2 wt% solution (r10). A missing fraction is not taken as the rest of 1:
the schema describes a solution, whose fractions are entered or follow from its
amounts, masses or volumes, so enter the fraction of every component. Entered
fractions that do not add up to 1 are reported as soon as the amounts, masses or
volumes, or a total, are known.

The fractions among one role describe a recipe as it is usually written: the
_solvent_volume_fraction_ of each solvent is the solvent ratio by volume, e.g. 0.8 and
0.2 for DMF:DMSO 4:1, and the _solute_mole_fraction_ of each solute is the molar ratio
of the solutes, e.g. 0.5 each for PbI2:MAI 1:1. With the _solvent_volume_ of the
solution they give the volume of each solvent: "1 mL of DMF:DMSO 4:1" is entered as
_solvent_volume_ = 1 mL and _solvent_volume_fraction_ = 0.8 for DMF and 0.2 for DMSO,
and DMF gets 0.8 mL, DMSO 0.2 mL.

The sub-section _molar_concentration_ is deprecated and kept for existing entries;
enter _molarity_ instead. Its _measured_concentration_ can no longer be entered; a
saved value serves as the molarity if that is empty. Its _calculated_concentration_ is no longer filled; saved values of
existing entries are kept.

__`SolutionPortion`__ makes a reference to another `Solution` entry and
specifies the portion of it that is used. The referenced solution stays one component
of the new solution; it is not dissolved into its substances. Its solvents and
solutes are listed in _contents_, scaled to the part used, each with its
contribution to the new solution, e.g. 2 g of sodium chloride from a fifth of a stock
solution with 10 g. Up to version 1.0.7 it was called `SolutionComponentReference`;
that name is deprecated and kept, so saved entries still load and are derived as
before.

```py
class SolutionPortion(SystemComponent):
    system: Solution
    volume: float
    mass: float
    fraction_used: float
    contents: list[SolutionComponent]  # derived
```

_fraction_used_ is the part of the referenced solution in the portion. A solution is
homogeneous, so the part is the same by mass and by volume: it follows from the mass
of the portion and the mass of the referenced solution, or from the volume of the
portion and the _measured_volume_ of the referenced solution. The volume before
mixing, _calculated_volume_, is not used, as volumes do not add up on mixing.

| Relation of `SolutionPortion` | Equation |
| --- | --- |
| r1 | _mass_ = _density_ of the referenced solution · _volume_ |
| r2 | _mass_ = _fraction_used_ · _mass_ of the referenced solution |
| r3 | _volume_ = _fraction_used_ · _measured_volume_ of the referenced solution |

Pouring or pipetting into another vessel never transfers all of a solution, so enter
the measured mass or volume of the portion. If the other components were added to the referenced
solution in its own vessel, nothing is lost: enter a _fraction_used_ of 1.

##### Solvents and solutes

The solvents and solutes of a solution are its components with the role solvent or
solute, and the substances that portions of other solutions bring. They are not
merged: water added directly and water from a stock solution are two entries, each
with its own share of the mass and the concentrations. The sub-sections
`Solution.solvents` and `Solution.solutes`, which listed the merged substances in
earlier versions, are deprecated and left empty.

The _solution_storage_ uses `SolutionStorage` section to describe storage conditions
, i.e., temperature and atmosphere, along with preparation and expiry dates.

#### SolutionPreparation

`nomad_material_processing.solution.general.SolutionPreparation`
describes the steps of solution preparation by extending
[`Process`](https://nomad-lab.eu/prod/v1/docs/howto/customization/base_sections.html#process).
Based on the steps added, it also creates a `Solution` entry and references it under the
_solution_ sub-section.

```py
class SolutionPreparation(Process, EntryData):
    solution_name: str
    solution: SolutionReference
    step: list[SolutionPreparationStep]
```

The generated `Solution` entry picks its name from _solution_name_, if specified.
Otherwise, it will be uniquely named as `"unnamed_solution_{i}"`, where `i` will be an
integer starting from 0. Currently, the following `SolutionPreparationStep` are defined:

- `AddSolutionComponent`: Adds a `SolutionComponent` or `SolutionPortion` to
_components_ list of the generated `Solution` entry. It also contains a sub-section
`measurement` which can be used to specify the methodology used for measuring the
component like pipetting and scaling.
```py
class AddSolutionComponent(SolutionPreparationStep):
    solution_component: Union(
        SolutionComponent,
        SolutionPortion,
    )
    measurement: MeasurementMethodology
```

- `Agitation`: Specifies the process of agitating the solution. There are more sections
inheriting this class and describing specific techniques:
`MechanicalStirring(Agitation)` and `Sonication(Agitation)`.

