# Relations

Many quantities of a schema follow from others: the mass of a component from its
volume and density, its molarity from its amount and the volume of the solution.
The module `nomad_material_processing.relations` lets a schema write such equations
down once, next to its quantities, and fill in the quantities that follow from them
in `normalize`. Which quantity can be populated from which others is then visible in
the schema itself, instead of being spread over conditions in `normalize`.

## Writing a relation

A relation is a method of the section, marked with the decorator `@relation`. In this
plugin relations are named `r1`, `r2`, … in the order of the class; the name itself
has no meaning. The method receives the definition of the quantity to solve for and
returns its value; it never writes anything. Its docstring is the equation, which is
used in warnings.

```py
from nomad_material_processing.relations import relation


class SolutionComponent(...):
    @relation
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case SolutionComponent.mass:
                return self.density * self.volume
            case SolutionComponent.volume:
                return self.mass / self.density
            case SolutionComponent.density:
                return self.mass / self.volume
```

Rules:

- **The `case` labels name what the relation may set.** `derive_values` fills in, and
  unsets after a disagreement, only the quantities with a `case`. A quantity the
  relation only reads, e.g. the component masses in m = Σ m_i, gets no `case`; the
  relation is still checked with it. The first `case` stands for the equation when
  the relation is checked. Only the labels of `match solve_for` count: another
  `match` in the relation, e.g. on a shape to choose the formula, names nothing. A
  relation without `match solve_for` raises a `ValueError`.
- **Each label is `<ClassName>.<quantity>`,** the definition of the quantity, so that
  an IDE can check it, go to it and rename it. `self.__class__.<quantity>` works too. The name must
  be the quantity's own name, not an alias. A label matches by this name, so both forms
  also match in a subclass that redefines the quantity, and for a quantity the class
  inherits. A label of another form, or one that is not a quantity of the section,
  raises a `ValueError`.
- **Missing inputs need no checks.** If an input is `None`, Python raises a
  `TypeError` (`None * ...`) or a `ZeroDivisionError`; both mean "not computable yet",
  and the relation is tried again in the next pass.
- **A relation that does not apply** raises `NotApplicable`: to a section, e.g.
  molality to a solvent, or to its inputs, e.g. a fraction of 1 or more where the part
  of a total is computed.
- **Sections that may be missing** are checked first, and the relation raises
  `NotApplicable` without them. `None.measured_volume` would raise an
  `AttributeError`, which is not caught, because a misspelt name raises it too:

  ```py
  if not self.is_in_solution():
      raise NotApplicable
  ```
- **Values of other sections are inputs only.** A relation may read values of other
  sections, e.g. `self.system.density` or `self.solution()`, but it is
  only used to set the quantities in its `case` labels, which belong to its own
  section. So an equation between quantities of two sections that is needed in both
  directions is written on each of them, e.g. `Solution.r5` derives the total
  solvent volume from a solvent, and `SolutionComponent.r11` derives each solvent's
  volume from the total.
- **Sums** use `total(...)` from `nomad_material_processing.utils`, which counts a
  missing term as "not computable" instead of summing the known terms:

  ```py
  @relation
  def r1(self, solve_for):
      """m = Σ m_i"""
      match solve_for:
          case Solution.mass:
              return total(component.mass for component in self.components)
  ```

- **Fractions of a total** are written as they read, value / Σ values. Their
  inverse needs `inverse_of_fraction(fraction, others)` from `solution.utils`, because
  the total contains the value that is looked for. It raises `NotApplicable` where no
  value exists, e.g. for a fraction of 1 or more:

  ```py
  others = [c for c in self.solution().contributions() if c is not self]
  match solve_for:
      case SolutionComponent.mass_fraction:
          return self.mass / total(c.mass for c in self.solution().contributions())
      case SolutionComponent.mass:
          return inverse_of_fraction(self.mass_fraction, [c.mass for c in others])
  ```

- **Unitless results need no conversion.** A ratio such as mass / mass may keep
  units like g/kg; for a quantity without unit, `derive_values` converts it to a plain
  number, e.g. 0.002 for 2 g/kg. A result with a physical unit raises a
  `DimensionalityError` there.
- **Tolerances.** Values agree with a relation if the first quantity in its `case`
  labels and the value the relation gives for it differ by at most `rtol`, relative
  to the larger of the two. The default, `DEFAULT_RTOL` = 1 %, suits values that are
  measured each on its own, e.g. a weighed mass, a pipetted volume and a density from
  the literature. A quantity that can be zero needs an absolute tolerance as well,
  in its unit, because near zero any relative difference is large:

  ```py
  @relation(rtol=1e-3, atol=1e-6 * ureg.mol)
  ```

## What `derive_values` does

`derive_values` fills in the empty quantities of a section that its relations can
compute from the values it has, and checks that the values agree with the relations.
It is called in `normalize`:

```py
def normalize(self, archive, logger):
    entered = populated(self)
    relations.derive_values(self, entered, logger, log_events=['disagreement'])
    super().normalize(archive, logger)
```

Its arguments:

| Argument | Meaning |
| --- | --- |
| `section` | The section whose relations are applied, usually `self`. A list of sections whose relations depend on each other can be passed instead; see [Several sections](#several-sections). |
| `entered` | The names of the quantities the user entered, taken with `populated(self)` before anything is written. Only these values are kept when values disagree. With a list of sections, a list of such sets. |
| `logger` | The logger of `normalize`; optional. |
| `group` | Apply only the relations of this group; all relations if `None`. |
| `log_events` | The events to log; nothing is logged by default. See [Logging](#logging). |

In detail, its behaviour is fixed:

- **It writes only empty quantities.** A quantity that has a value is never changed
  by a relation, whether the value was entered or derived before.
- **It writes a value only if the relation can compute it.** An input that is `None`
  makes the relation not computable, and the quantity stays empty.
- **It repeats until nothing changes,** so a value derived by one relation can be the
  input of another, whatever their order in the code.
- **It then checks each relation whose quantities all have a value,** with the
  tolerance `rtol` of the relation. If one does not hold, it unsets every value of the
  section that is not in `entered`, for all relations of the section (of the group
  applied), not only those that disagree: it cannot tell which entered value is
  wrong, so any derived value may be affected.
- **It logs only what it is asked to log** (see below).

What counts as entered is decided by the caller through `entered`. If the values
agree up to rounding, the result does not depend on the order of the relations. If
they agree only within a larger tolerance, and two relations can give the same
quantity, the relation that fills it first wins: the value is then accurate to the
tolerance. If the values do not agree, every value outside `entered` is unset,
whichever relation derived it.

## Logging

`derive_values` logs nothing unless the caller passes a `logger` and names the events
in `log_events`:

| Event | Level | Message (example) |
| --- | --- | --- |
| `'disagreement'` | warning | `The entered values of "X" do not agree: m = ρ · V is off by 12 %, tolerance 1 %. Entered: density=800 g/l, mass=900 mg, volume=1 ml. No values were derived.` |
| `'deviation'` | info | `Values of "X" differ within the tolerance of their relations: m = ρ · V is off by 0.3 %, tolerance 1 %.` |
| `'derived'` | info | `Derived values of "Rectangle": height = 3 m (A = w · h).` |
| `'not_derived'` | info | `Values of "Rectangle" that cannot be derived: area, height.` |

A disagreement is reported in one message per section. It names each equation that
does not hold, compared on its first quantity, and the values other relations derived
for it, e.g. the mass of a solution from the sum of its components when it is checked
against density and volume:
`m = ρ · V is off by 10 %, tolerance 1 % (mass = 1.405 g from m = Σ m_i)`.
Entered values contradict each other in both cases, directly or through a derived
value.

`derive_values` remembers which relation set a value only during one call. The
`'derived'` message of a call lists the values set in that call; values an earlier
call derived are not repeated.

## Using relations in a schema

How a schema uses relations is its own choice. The solution schemas of this plugin
follow this pattern, which is recommended for new schemas:

```py
from nomad_material_processing import relations
from nomad_material_processing.relations import populated


def normalize(self, archive, logger):
    entered = populated(self)
    ...  # values that are not relations, e.g. a lookup in a database
    relations.derive_values(self, entered, logger, log_events=['disagreement'])
    super().normalize(archive, logger)
```

- `entered = populated(self)` as the first statement records the values that were
  in the raw file, before anything is derived. Passed to `derive_values`, it makes
  sure that only derived values are unset when entered values disagree; the entered
  ones stay, and the warning lets the user tell measurement scatter from a wrong
  value.
- A value that is derived by other means, e.g. the molar mass from PubChem, is set
  after `entered` is taken and before `derive_values`, so it counts as derived.
- `log_events=['disagreement']` reports contradictions, which the user should see:
  they are why derived values stay empty. Missing values are the normal state of an
  entry that is being filled in, so `'not_derived'` is left out.

In this plugin, `SolutionComponent` derives its mass, volume, density and amount of
substance this way, and `Solution` its mass, density and volume; the relations of
each section are listed in [Schemas](schemas.md#solutions).

## Several sections

When the relations of several sections depend on each other, as the mole fractions of
all components of a solution do, pass them together: `derive_values(sections,
entered, logger)` with a list of sections and a list of their entered sets applies
the relations in passes over all sections until none of them changes, and reports
disagreements once per section. Each section brings the relations of its own class.

A section that plays a different role, and so needs other relations, is a different
class; the class says which relations apply, so no caller has to choose them. A
relation that reads its context, e.g. the solution a component is in, raises
`NotApplicable` where that context is missing, so the same class also works on its
own.

## Groups

`@relation(group='...')` puts a relation into a group, and
`derive_values(..., group=...)` applies only the relations of that group; without a
group it applies all relations. Groups are for choices within one role, made by the
caller:

- **Alternative models** of the same quantity that must not be applied together,
  e.g. a film thickness from the deposition rate or from a quartz crystal
  microbalance.
- **A subset on purpose,** e.g. recomputing only the concentrations for a new final
  volume.
- **Independent families** of relations in one section: a disagreement unsets only
  the derived values of the group applied, so a wrong value in one family keeps the
  values derived in the other.

## Example: a new relation

A gas section with pressure, volume, temperature and amount of substance could
derive the missing one from the ideal gas law:

```py
from nomad.units import ureg

from nomad_material_processing import relations
from nomad_material_processing.relations import populated, relation


class Gas(...):
    @relation
    def r1(self, solve_for):
        """p · V = n · R · T"""
        R = ureg.molar_gas_constant
        match solve_for:
            case Gas.amount_of_substance:
                return self.pressure * self.volume / (R * self.temperature)
            case Gas.pressure:
                return self.amount_of_substance * R * self.temperature / self.volume
            case Gas.volume:
                return self.amount_of_substance * R * self.temperature / self.pressure
            case Gas.temperature:
                return self.pressure * self.volume / (self.amount_of_substance * R)

    def normalize(self, archive, logger):
        entered = populated(self)
        relations.derive_values(self, entered, logger, log_events=['disagreement'])
        super().normalize(archive, logger)
```

## Limits of `populated` as the entered values

With the pattern above, entered values are what the raw file of an entry contains.
The current NOMAD GUI saves only what the user edits. The classic GUI also saves
derived values, which then count as entered: if an input is changed there later, a
value derived from it does not follow, and the disagreement is reported.
