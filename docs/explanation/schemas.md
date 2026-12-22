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

The comments give the unit in which a quantity is stored; the ELN may show it in
another one, e.g. a mass in g and a volume in mL.

```py
class Solution(CompositeSystem, EntryData):
    ph_value: float  # dimensionless
    mass: float  # kg
    calculated_volume: float  # L
    solvent_volume: float  # L
    measured_volume: float  # L, alias: volume
    density: float  # g/mL
    components: list[BaseSolutionComponent]  # SolutionComponent or SolutionPortion
    solution_storage: SolutionStorage
```

##### Entered and derived values

Entered values are kept. A missing value is derived only through the relations below
(numbered as in the code; see [Relations](relations.md)); otherwise it stays empty.
Entered values agree if they differ by at most 2.5 %; if not, nothing is derived from
them and a warning gives the difference.

Each description says whether a quantity holds _before mixing_ (as weighed or
pipetted), _after mixing_, or is _invariant_ (masses, amounts and the fractions built
from them). Volumes do not add up on mixing: _calculated_volume_ is the sum of the
component volumes before mixing, _measured_volume_ the volume of the solution, which
concentrations use. A mass and density that version 1.0.7 and earlier summed over only
some components are removed and derived again. So is a density those versions computed
from _calculated_volume_ when no volume was measured: it would make up a measured volume.

| Relation of `Solution` | Equation |
| --- | --- |
| r1 | _mass_ = Σ _mass_ of all components |
| r2 | _mass_ = _density_ · _measured_volume_ |
| r3 | _calculated_volume_ = Σ _volume_ of all components |
| r4 | _solvent_volume_ = Σ _volume_ of the solvent contributions |
| r5 | _solvent_volume_ = _volume_ / _solvent_volume_fraction_ of a solvent |

!!! info
    The classic GUI also saves derived values, which then count as entered: after an
    input changes there, a disagreement is reported instead of the value following.
    The current GUI saves only what you edit.

##### Components

_components_ lists what was added: pure substances (`SolutionComponent`) and portions
of other `Solution` entries (`SolutionPortion`).

__`SolutionComponent`__ extends `PureSubstanceComponent`; the substance is looked up
in PubChem from _substance_name_.

```py
class SolutionComponent(PureSubstanceComponent):
    component_role: Enum('Solvent', 'Solute')
    # before mixing
    volume: float  # L
    density: float  # g/mL
    amount_per_solvent_volume: float  # mol/L, solutes only
    volume_fraction: float  # dimensionless
    solvent_volume_fraction: float  # dimensionless, solvents only
    # invariant (before and after mixing)
    mass: float  # kg
    molar_mass: float  # g/mol
    amount_of_substance: float  # mol
    molality: float  # mol/kg, solutes only
    mole_fraction: float  # dimensionless
    solute_mole_fraction: float  # dimensionless, solutes only
    mass_fraction: float  # dimensionless
    # after mixing
    molarity: float  # mol/L
    mass_concentration: float  # g/L
    molar_concentration: MolarConcentration  # deprecated
```

| Relation of `SolutionComponent` | Equation |
| --- | --- |
| r1 | _mass_ = _density_ · _volume_ |
| r2 | _amount_of_substance_ = _mass_ / _molar_mass_ |

The molar mass is entered or taken from PubChem. r2 accepts 3 %, because version 1.0.7
and earlier converted with the exact mass, up to about 2 % off. If PubChem does not
find a substance, enter its molar mass; without a formula it adds no elements to the
elemental composition.

Concentrations and fractions are the component's **contribution** to the solution,
derived for all components together:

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

Design choices:

- A missing fraction is not completed by the rest of 1. Incomplete specifications 
possible, but will not auto-complete.
- The _contents_ of a portion get their fractions derived, never entered. With a
  portion, give the total (_solvent_volume_) or the volumes, not only fractions.

Examples:

- 1 mol/L of lead iodide per solvent volume in 1 mL of DMF: 1 mmol, 461 mg.
- "1 mL of DMF:DMSO 4:1": _solvent_volume_ = 1 mL, _solvent_volume_fraction_ 0.8
  and 0.2.
- "PbI2:MAI 1:1": _solute_mole_fraction_ 0.5 each.
- Half of a stock with 1 mL of DMF, plus DMSO at a _solvent_volume_fraction_ of 0.5:
  with _solvent_volume_ = 1 mL, DMSO gets 0.5 mL.

_molar_concentration_ is deprecated: enter _molarity_. A saved
_measured_concentration_ still serves as the molarity.

__`SolutionPortion`__ is a measured part of another `Solution` entry. Its solvents and
solutes are listed in _contents_, scaled to the part used, with their contributions to
the new solution. The former name `SolutionComponentReference` is deprecated but
still loads as an alias to the same class.

```py
class SolutionPortion(SystemComponent):
    system: Solution
    volume: float  # L
    mass: float  # kg
    fraction_used: float  # dimensionless
    contents: list[SolutionComponent]  # derived
```

_fraction_used_ is the same by mass and by volume, as a solution is homogeneous. It
uses _measured_volume_, never _calculated_volume_.

| Relation of `SolutionPortion` | Equation |
| --- | --- |
| r1 | _mass_ = _density_ of the referenced solution · _volume_ |
| r2 | _mass_ = _fraction_used_ · _mass_ of the referenced solution |
| r3 | _volume_ = _fraction_used_ · _measured_volume_ of the referenced solution |

Enter the measured mass or volume of the portion. Enter a _fraction_used_ of 1 only if
the other components were added to the referenced solution in its own vessel.

##### Solvents and solutes

The solvents and solutes are the components with that role and the _contents_ of
portions. They are not merged: water added directly and from a stock are two entries.
`Solution.solvents` and `Solution.solutes` are deprecated and left empty.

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
    solution_component: BaseSolutionComponent  # SolutionComponent or SolutionPortion
    measurement: MeasurementMethodology
```

- `Agitation`: Specifies the process of agitating the solution. There are more sections
inheriting this class and describing specific techniques:
`MechanicalStirring(Agitation)` and `Sonication(Agitation)`.

