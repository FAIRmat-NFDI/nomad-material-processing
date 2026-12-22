# Relations

Many quantities of a schema follow from others: the mass of a component from its
volume and density, its molarity from its amount and the volume of the solution.
The module `nomad_material_processing.relations` lets a schema write such equations
down once, next to its quantities, and fill in the quantities that follow from them
in `normalize`. Which quantity can be populated from which others is then visible in
the schema itself, instead of being spread over conditions in `normalize`. After population
all the data is checked for consistency within the given tolerances. If at least one 
inconsistency is detected, all quantities accessed by the relations of the sction 
(or if defined the relations group) are reset to user input. Warnings can be logged in
 this case.

## Writing a relation

A relation is a method of the section, marked with the decorator `@relation`. In this
plugin relations are named `r1`, `r2`, … in the order of the class; the name itself
has no meaning. We recommend this convention: the short names are unlikely to clash
with a quantity or sub-section, and a subclass replaces or switches off a relation by
defining a method of the same name (see [Inheritance](#inheritance)). A quantity of
the same name, e.g. in an uploaded schema, would leave the relation in place but hide
it as an attribute, so `self.r1` and `super().r1` no longer reach it.

The method receives the definition of the quantity to solve for and returns its value;
it never writes anything. Its docstring is the equation, which is used in warnings.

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

- **The `case` labels name what the relation may set.** Only the `case` labels of `match solve_for` are read as
  quantities to set. A relation without `match solve_for` raises a `ValueError`. The first `case` stands for the equation when
  the relation is checked. 
- **Each label is `<ClassName>.<quantity>`,** `self.__class__.<quantity>` works too (no aliases). A label matches by this name, so both forms
  also match in a subclass that redefines the quantity, and for a quantity the class
  inherits. A label of another form, or one that is not a quantity of the section,
  raises a `ValueError`.
- **Missing inputs need no checks.** `TypeError` and `ArithmeticError` (a division by
  zero, an overflow) are handled on derivation. A result that is NaN, infinite or
  complex, e.g. from an entered infinity or the square root of a negative number, is
  not set either.
- **A relation that does not apply raises `NotApplicable`**: For example:

  ```py
  if not self.is_in_solution():
      raise NotApplicable
  ```
- **Values of other sections are inputs only.** A relation may read values of other
  sections, e.g. `self.system.density` or `self.solution()`, but never list them in solve_for. 
  This leads to a clear encapsulation of populating quantities. A label whose class is not the section's class or one of its bases raises a
  `ValueError`.

- **Tolerances.** Values agree with a relation if the first quantity in its `case`
  labels and the value the relation gives for it differ by at most `rtol`, relative
  to the larger of the two. The default, `DEFAULT_RTOL` = 2.5 %, suits values that
  are measured each on its own, e.g. a weighed mass, a pipetted volume and a density
  from the literature: a pipette near the bottom of its range, a viscous solvent, a
  mass of a few milligrams or a density at another temperature are each off by
  about 1 %, and their errors add up. A quantity that can be zero needs an absolute tolerance as well,
  in its unit, because near zero any relative difference is large:

  ```py
  @relation(rtol=1e-3, atol=1e-6 * ureg.mol)
  ```
  Set `rtol` to how exact the relation is; it also decides the order in which
  relations fill a quantity (see below). `atol` is only for values that can be zero;
  it does not affect the order.
  **Note that whenever at least one relation in a section is not satified, all relations of this section (or if defined the relation group) are treated as 'inconsistent' and the population is reset to user input with a warning if set in log_events (default is yes)**

### Inheritance

Relations are inherited like Python methods, with one exception: only methods can
replace a relation. A quantity, sub-section or property of the same name, e.g. from
an uploaded schema, leaves the relation as it is. Python, and so the NOMAD metainfo,
would let it hide the method without an error.

| A subclass … | Result |
| --- | --- |
| does not define the name | It inherits the relation. |
| defines a new relation | Both the inherited and the new relations apply. |
| defines a relation of the same name | It replaces the relation of its base, including `rtol`, `atol` and `group`; `super().r1(solve_for)` calls the base relation. |
| defines a plain method of the same name, i.e. without `@relation` | The relation is switched off, without an error, as Python replaces a method. |
| defines a quantity, sub-section or property of the same name | **The relation still applies** (unlike Python). |
| has several bases that define the name | The first in the method resolution order wins. |

The `case` labels of an inherited relation may name the base class, e.g.
`case Square.area:`; they still match in the subclass.

## What `derive_values` does

`derive_values` fills in the empty quantities of a section that its relations can
compute from the values it has, and checks that the values agree with the relations.
It is called in `normalize`:

```py
def normalize(self, archive, logger):
    entered = populated(self)
    relations.derive_values(self, entered, logger)
    super().normalize(archive, logger)
```

Its arguments:

| Argument | Meaning |
| --- | --- |
| `section` | The section whose relations are applied, usually `self`. A list of sections whose relations depend on each other can be passed instead; see [Several sections](#several-sections). |
| `entered` | The names of the quantities the user entered, taken with `populated(self)` before anything is written. Only these values are kept when values disagree. With a list of sections, a list of such sets. |
| `logger` | The logger of `normalize`; optional. |
| `group` | Apply only the relations of this group; all relations if `None`. |
| `log_events` | The events to log; by default `('disagreement', 'not_finite', 'multi_fill')`. See [Logging](#logging). |

In detail, its behaviour is two steps:

1. Deriving new values:
- **It writes only empty quantities.** A quantity that has a value is never changed
  by a relation, whether the value was entered or derived before.
- **It writes a value only if the relation can compute it.** An input that is `None`
  makes the relation not computable, and the quantity stays empty.
- **It repeats until nothing changes,** so a value derived by one relation can be the
  input of another, whatever their order in the code.
2. Checking the consistency of the data and (potential) data reset:
- **It checks each relation whose quantities all have a value,** with the
  tolerance `rtol` of the relation. If one does not hold, it unsets every value of the
  section that is not in `entered`, for all relations of the section (of the group
  applied), not only those that disagree: it cannot tell which entered value is
  wrong, so any derived value may be affected.
- **It does the same if a value of the section is not a finite number** (NaN or
  infinity), also a value that no relation solves for: 1 g with a molar mass of ∞
  g/mol would give 0 mol, which looks like a valid amount.
- **It then unsets what was derived from the unset values,** also in other sections:
  each derived value whose relation can no longer compute it, or now gives another
  value because it reads other inputs when some are missing, e.g. the mass of a
  solution summed from a component mass that was unset. Values that do not depend on
  an unset value stay, also those derived from the entered values of the section that
  disagrees.
- **It logs different events if asked** (see below).

**The order of the relations.** When two relations can fill the same quantity, the
first one fills it and the other is checked against that value with its own
tolerance. A value from a relation with a wide tolerance may be off by more than a
narrow one allows, and the check would then report a disagreement. So
`derive_values` fills one quantity at a time, always with the relation of smallest
`rtol` that can compute a value at that moment; relations with the same `rtol` keep
their order of definition, base classes first. A wide relation fills only when no
narrower one can, e.g. when the inputs of the narrow one are not yet known; the
narrow relation is then only checked against that value.

Above `MULTI_FILL_ABOVE_OPTIONS` = 500 derivation options (about 20 solution
components), `derive_values` fills several values per pass to save time and logs
`'multi_fill'`; see the comment at that constant in `relations.py`.

## Logging

`derive_values` logs the events named in `log_events` if the caller passes a
`logger`. By default it logs `'disagreement'`, `'not_finite'` and `'multi_fill'`;
pass `log_events=()` to log nothing:

| Event | Level | Message (example) |
| --- | --- | --- |
| `'disagreement'` | warning | `The entered values of "X" do not agree: m = ρ · V is off by 12 %, tolerance 2.5 %. Entered: density=800 g/l, mass=900 mg, volume=1 ml. No values were derived.` |
| `'deviation'` | info | `Values of "X" differ within the tolerance of their relations: m = ρ · V is off by 0.3 %, tolerance 2.5 %.` |
| `'derived'` | info | `Derived values of "Rectangle": height = 3 m (A = w · h).` |
| `'not_derived'` | info | `Values of "Rectangle" that cannot be derived: area, height.` |
| `'not_finite'` | warning | `Values of "Rectangle" that are not finite numbers: area. No values were derived from them.` |
| `'multi_fill'` | info | `Values of "Solution" were filled several per pass (2007 derivation options): a relation with a narrower tolerance may not have filled first. If values are reported to disagree, check them against each relation's tolerance.` |

A disagreement is reported in one message per section. It names each equation that
does not hold, compared on its first quantity, and the values other relations derived
for it, e.g. the mass of a solution from the sum of its components when it is checked
against density and volume:
`m = ρ · V is off by 10 %, tolerance 2.5 % (mass = 1.405 g from m = Σ m_i)`.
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
    relations.derive_values(self, entered, logger)
    super().normalize(archive, logger)
```

- `entered = populated(self)` as the first statement records the values that were
  in the raw file, before anything is derived. Passed to `derive_values`, it makes
  sure that only derived values are unset when entered values disagree; the entered
  ones stay, and the warning lets the user tell measurement scatter from a wrong
  value.
- A value that is derived by other means, e.g. the molar mass from PubChem, is set
  after `entered` is taken and before `derive_values`, so it counts as derived.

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
        relations.derive_values(self, entered, logger)
        super().normalize(archive, logger)
```

## Limits of `populated` as the entered values

With the pattern above, entered values are what the raw file of an entry contains.
The current NOMAD GUI saves only what the user edits. The classic GUI also saves
derived values, which then count as entered: if an input is changed there later, a
value derived from it does not follow, and the disagreement is reported.
