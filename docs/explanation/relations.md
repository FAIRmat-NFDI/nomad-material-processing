# Relations

Many quantities of a schema follow from others: the mass of a component from its
volume and density, its molarity from its amount and the volume of the solution.
The module `nomad_material_processing.relations` lets a schema write such equations
down once, next to its quantities, and fill in the quantities that follow from them
in `normalize`. Which quantity can be populated from which others is then visible in
the schema itself, instead of being spread over conditions in `normalize`.

## Writing a relation

A relation is a method of the section, marked with the decorator `@relation`, which
lists the quantities the equation connects. In this plugin relations are named `r1`,
`r2`, … in the order of the class; the name itself has no meaning. The method
receives the name of the quantity to solve for and returns its value; it never writes
anything. Its docstring is the equation, which is used in warnings.

```py
from nomad_material_processing.relations import relation


class SolutionComponent(...):
    @relation('mass', 'volume', 'density', group='before mixing')
    def r1(self, solve_for):
        """m = ρ · V"""
        match solve_for:
            case 'mass':
                return self.density * self.volume
            case 'volume':
                return self.mass / self.density
            case 'density':
                return self.mass / self.volume
```

Rules:

- **One `case` per listed quantity.** Every quantity in the decorator can be the one
  that is missing, so every one needs its rearrangement. A missing `case` raises a
  `ValueError`.
- **Missing inputs need no checks.** If an input is `None`, Python raises a
  `TypeError` (`None * ...`) or a `ZeroDivisionError`; both mean "not computable yet",
  and the relation is tried again in the next pass.
- **Inputs that allow no value** raise `NotComputable`, e.g. a fraction of 1 or more
  where the part of a total is computed.
- **Values of other sections are inputs only.** A relation may read
  `self.system.density` or `self.m_parent.measured_volume`, but only the quantities
  listed in the decorator are ever written.
- **Sums** use `total(...)`, which counts a missing term as "not computable" instead of
  summing the known terms:

  ```py
  @relation('mass')
  def r1(self, solve_for):
      """m = Σ m_i"""
      match solve_for:
          case 'mass':
              return total(component.mass for component in self.components)
  ```

- **Unitless results** of a ratio are converted with `.to('').magnitude`: pint keeps
  g/kg as the unit of a ratio, and a quantity without unit would store 200 for 0.2.

## What `derive_values` does

`derive_values(section, entered, logger=None, group=None, log_events=())` applies the
relations of a section (of one `group`, if given). Its behaviour is fixed:

- **It writes only empty quantities.** A quantity that has a value is never changed
  by a relation, whether the value was entered or derived before.
- **It writes a value only if the relation can compute it.** An input that is `None`
  makes the relation not computable, and the quantity stays empty.
- **It repeats until nothing changes,** so a value derived by one relation can be the
  input of another, whatever their order in the code.
- **It then checks each relation whose quantities all have a value,** with a relative
  tolerance of 10⁻⁶ (`RTOL`). If one does not hold, it unsets every quantity of the
  relations that is not in `entered`. It returns whether all relations hold.
- **It logs only what it is asked to log** (see below).

What counts as entered is decided by the caller through `entered`. If the values
agree, the result does not depend on the order of the relations; if they do not,
every value outside `entered` is unset, whichever relation derived it.

## Logging

`derive_values` logs nothing unless the caller passes a `logger` and names the events
in `log_events`:

| Event | Level | Message (example) |
| --- | --- | --- |
| `'disagreement'` | warning | `The entered values of "X" do not agree exactly: m = ρ · V is off by 12 %. Entered: density=800 g/l, mass=900 mg, volume=1 ml. No values were derived.` |
| `'derived'` | info | `Derived values of "Rectangle": height = 3 m (A = w · h).` |
| `'not_derived'` | info | `Values of "Rectangle" that cannot be derived: area (A = w · h needs height).` |

A disagreement is reported in one message per section. A relation can fail in two
ways, and the message says which:

- **The entered values of one relation do not agree**, as in the example above. The
  message names the equation that does not hold.
- **Two relations give a quantity different values**, e.g. the mass of a solution
  from the sum of its components and from its density and volume. The message names
  both values and both relations:
  `mass is 1.405 g from m = Σ m_i but 1.568 g from m = ρ · V (off by 10 %)`.

Both are reported at the same level: in both, entered values contradict each other,
directly or through a derived value.

Derived values are reported once, by the first call that logs them, even if an earlier
call without a logger derived them.

## Using relations in a schema

How a schema uses relations is its own choice. The solution schemas of this plugin
follow this pattern, which is recommended for new schemas:

```py
from nomad_material_processing import relations
from nomad_material_processing.relations import populated


def normalize(self, archive, logger):
    entered = populated(self)
    ...  # values that are not relations, e.g. a lookup in a database
    relations.derive_values(
        self, entered, logger, group='before mixing', log_events=['disagreement']
    )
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

## Groups

`@relation(..., group='in solution')` puts a relation into a group, and
`derive_values(..., group=...)` applies only that group; without a group it applies
all relations of the section. Groups are useful when a relation depends on values
that another section derives later. A solution component, for example, is normalized
before its solution: it applies the group `before mixing` itself, and the solution
applies the group `in solution` to it once the volume of the solution is known.

When the relations of several sections depend on each other, as the mole fractions of
all components of a solution do, pass them together: `derive_values(sections,
entered, logger, group)` with a list of sections and a list of their entered sets
applies the relations in passes over all sections until none of them changes, and
reports disagreements once.

## Example: a new relation

A gas section with pressure, volume, temperature and amount of substance could
derive the missing one from the ideal gas law:

```py
from nomad.units import ureg

from nomad_material_processing import relations
from nomad_material_processing.relations import populated, relation


class Gas(...):
    @relation('amount_of_substance', 'pressure', 'volume', 'temperature')
    def r1(self, solve_for):
        """p · V = n · R · T"""
        R = ureg.molar_gas_constant
        match solve_for:
            case 'amount_of_substance':
                return self.pressure * self.volume / (R * self.temperature)
            case 'pressure':
                return self.amount_of_substance * R * self.temperature / self.volume
            case 'volume':
                return self.amount_of_substance * R * self.temperature / self.pressure
            case 'temperature':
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
