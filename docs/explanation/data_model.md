## NOMAD Material Processing: a Community plugin

The NOMAD Material Processing Plugin contains schemas for different synthesis methods.
An overview of the package structure is shown below.

### Technical description

There are some technical aspects to understand the Python package built for this plugin, they are not crucial for the data model understanding itself:

- It is structured according to the [src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/).
- It is a [regular Python package](https://docs.python.org/3/reference/import.html#regular-packages), i. e., the structure is defined by the presence of `__init__.py` files. Each of these files contains one or multiple [entry points](https://nomad-lab.eu/prod/v1/staging/docs/howto/plugins/plugins.html#plugin-entry-points). These are used to load a portion of the code within your NOMAD through a specific section in the `nomad.yaml` file.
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

### Data model description

Each method has a dedicated [module](https://docs.python.org/3/tutorial/modules.html), i. e., a python file.

#### nomad_material_processing.general

A very general module containing several categories of classes:

- an abstract process class `SampleDeposition` that is inherited in the specific processes such as MOVPE, MBE, PLD, etc.
- `Substrate` and `CrystallineSubstrate` entities, the support used in `SampleDeposition` activities.
- `ThinFilm` entity, usually created during `SampleDeposition` activities.
- `ThinFilmStack` in case of processes producing multilayer samples. This class also contains a reference to the `Substrate`.
- `Geometry` and its [subclasses](../reference/references.md#subclass), defining the commonly found macroscopic shapes of a sample. It is a [subsection](../reference/references.md#subsection) composed within the `Substrate`. They include `Parallelepiped`, `SquareCuboid`, `RectangleCuboid`, `TruncatedCone`, `Cylinder`, `CylinderSector`, `IrregularParallelSurfaces`.
- `Miscut` another [subsection](../reference/references.md#subsection) of  `Substrate` to specify the miscut of the orientation of the surface in terms of angular deviation toward crystallographic directions.
- `CrystalProperties` and `ElectronicProperties`, found as [subsection](../reference/references.md#subsection) of sample entities that need these parameters.
- simple activities performed on samples: `Etching`, `Annealing`, `Cleaning`. They also include a `Recipe` that can be referenced inside to avoid repetition for routine tasks.
- `TimeSeries` a general class that shapes every kind of parameters logged along a time window. The quantities referring to the measured parameter are `value` and `time`. `set_value` and `set_time` can also be specified, as they usually differ from the measured ones. Several [subclasses](../reference/references.md#subclass) inheriting from this one can be found nested in the package.

#### nomad_material_processing.vapor_deposition.general

The classes and now specified toward a specified group of techniques. The master class in this module is `VaporDeposition`, inheriting from `SampleDeposition`.

The other classes found here are specifying the [subsections](../reference/references.md#subsection) found in the steps of the `VaporDeposition` process.
`VaporDepositionStep` contains three [subsections](../reference/references.md#subsection) allowing to describe the parameters usually recorded during an experiment:

- `VaporDepositionSource` the metadata on which kind of source will bring the raw material in the reaction chamber.
This class is in turn composed by three distinct elements, namely the `Component` material to be evaporated, the `EvaporationSource` that is the element that produces the vapor, and `MolarFlowRate` that is a time series recording the molar flux exiting the source. This is used as a list within the `VaporDepositionStep` because many sources can be present at the same time.
- `SampleParameter` this [subsection](../reference/references.md#subsection) hosts the references to the `ThinFilm` deposited and the `ThinFilmStack` or `Substrate` used as support of the deposition. This [subsection](../reference/references.md#subsection) is also used to record sample-specific parameters in the process, such as temperature, or growth rate. This is a list because many samples can be grown at the same time.
- `ChamberEnvironment` collects the metadata connected to the whole reaction chamber that cannot be linked to one single sample. It usually contains temperature or `GasFlow` [subsections](../reference/references.md#subsection).

These three [subsections](../reference/references.md#subsection) are the backbone of the `VaporDeposition` process and they are usually inherited whenever a specific experiment requires to extend them.

#### nomad_material_processing.vapor_deposition.cvd.general

This module contains specifications of `VaporDepositionSource` and `TimeSeries` commonly adopted in CVD techniques:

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

#### nomad_material_processing.vapor_deposition.cvd.movpe



#### nomad_material_processing.vapor_deposition.pvd
#### nomad_material_processing.vapor_deposition.pvd.general
#### nomad_material_processing.vapor_deposition.pvd.mbe
#### nomad_material_processing.vapor_deposition.pvd.pld
#### nomad_material_processing.vapor_deposition.pvd.sputtering
#### nomad_material_processing.vapor_deposition.pvd.thermal
#### nomad_material_processing.solution.general

`solution.general` module contains the following entry sections (used to create
NOMAD [entries](https://nomad-lab.eu/prod/v1/docs/reference/glossary.html#entry)):

##### `Solution`
Describes liquid solutions by extending the
[`CompositeSystem`](https://nomad-lab.eu/prod/v1/docs/howto/customization/base_sections.html#system) with quantities: _pH_, _mass_,
_calculated_volume_, _solvent_volume_, _measured_volume_, _density_, and the
sub-section _solution_storage_.

The comments give the unit in which a quantity is stored; the ELN may show it in
another one, e.g. a mass in g and a volume in mL.

```py
# pseudocode for `Solution` datamodel
class Solution(CompositeSystem, EntryData):
    ph_value: float  # dimensionless
    mass: float  # kg
    calculated_volume: float  # L
    solvent_volume: float  # L
    measured_volume: float  # L
    density: float  # g/mL
    components: list[BaseSolutionComponent]  # SolutionComponent or SolutionPortion
    solution_storage: SolutionStorage
```

Whatever you enter is kept as entered. A missing value is derived only if it follows
exactly from the entered ones, through relations such as _mass_ = Σ _mass_ of all
components; otherwise it stays empty. _calculated_volume_ is the sum of the component
volumes before mixing, _measured_volume_ the volume of the solution: concentrations
per volume of solution use _measured_volume_ only. All relations are listed in
[Schemas](schemas.md#solutions).

The _components_ sub-section, inherited from `CompositeSystem` and re-defined, lists
what was added to the solution: pure substances (`SolutionComponent`) and portions of
other `Solution` entries (`SolutionPortion`).

`SolutionComponent` extends `PureSubstanceComponent`. The _pure_substance_
sub-section specifies the chemical compound and is looked up in PubChem from
_substance_name_. The component holds its values before mixing (as weighed or
pipetted), invariant values (e.g. masses and amounts) and values after mixing
(concentrations per volume of the solution).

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

`SolutionPortion` makes a reference to another `Solution` entry and
specifies the portion of it that is used, by its mass, volume or _fraction_used_. The
referenced solution stays one component; its solvents and solutes are listed in
_contents_, scaled to the part used, each with its contribution to the new solution.

```py
class SolutionPortion(SystemComponent):
    system: Solution
    volume: float  # L
    mass: float  # kg
    fraction_used: float  # dimensionless
    contents: list[SolutionComponent]  # derived
```

The solvents and solutes of a solution are its components with the role solvent or
solute, and the substances that portions of other solutions bring. They are not
merged: water added directly and water from a stock solution are two entries, each
with its own share of the mass and the concentrations. The sub-sections
`Solution.solvents` and `Solution.solutes`, which listed the merged substances in
earlier versions, are deprecated and left empty.

The _solution_storage_ uses `SolutionStorage` section to describe storage conditions
, i.e., temperature and atmosphere, along with preparation and expiry dates.

##### `SolutionPreparation`
Extends [`Process`](https://nomad-lab.eu/prod/v1/docs/howto/customization/base_sections.html#process)
to describe the recipe for solution preparation. It generates a `Solution` entry based
on the data added to it.


!!! todo: add description of each module