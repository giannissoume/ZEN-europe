# CDR model variants and delayed uptake

Use the IDs in `data/models.yaml` with
`zen-europe --model`. These are ZEN-Europe model variants. ZEN-garden
scenarios are variations evaluated within a generated dataset. The
[baseline tutorial](tutorials.rst) explains how variants inherit settings
and how to override them.

| Standalone variant | Added removal pathway |
| --- | --- |
| `bcr` | Biochar soil application |
| `erw_only` | Enhanced rock weathering |
| `oae_only` | Liming ocean alkalinity enhancement |
| `electrochemical_oae_only` | Electrochemical seawater mineralization |

The branch's `baseline` variant disables soil biochar application and
retains biochar-to-hard-coal substitution. The branch's generation config
uses 2026–2050 on a four-year grid with 35 aggregated operating time steps per
model year. Consult the generated element
`sources.md` for default values, derivations and source notes. The 22-unit
rollout comparisons use project-specific overrides in the archived Euler
input bundles.

In this fork, pyrolysis capacity, CAPEX and fixed O&M are per unit of
**biochar output**. The market report already measures biochar capacity; the
upstream oil-reference conversion is not applied. Per MWh of biochar, pyrolysis
also delivers `0.24 / 0.45` MWh to `district_heat` and `0.19 / 0.45` MWh to `oil`.
Producing biochar does not itself earn a soil removal credit.

The v2.12.1 sector coverage and diffusion fit apply to these variants. In
particular, pyrolysis uses the fitted thermal proxy and conventional electrolysis
uses the offshore-wind proxy. The historical seawater rollout comparisons
specify a fixed 13% rate.

## Defaults for new OAE variants

For new variants that use the defaults, both OAE pathways are first eligible
in 2034. Seawater mineralization uses `reference_carrier = hydrogen` and
`capacity_addition_unbounded = 0`. When diffusion is active, seawater
mineralization defaults to the fitted thermal rate. Liming uses a 13% annual
`max_diffusion_rate` when a rollout is
enabled. Set its `rollout_annual_diffusion_rate` to `null` to use the fitted
thermal rate.

The existing comparison variants, including the standalone OAE variants
listed above, keep their original settings in `data/models.yaml`. The
selected combined variant enables delayed ERW and uses the provisional
liming allowance described below.

## Historical olivine-reference rollout

Generate the rollout sensitivity with
`zen-europe --model bcr_erw_oae_electrochemical_rollout`. It inherits
`bcr_erw_oae_electrochemical`, the comparison without a dedicated
electrochemical rollout. The coastal capacity limits still apply.

The sensitivity provides one shared allowance per four-year investment period
from 2030, plus the native diffusion term from earlier builds. The optimizer
can split the allowance among eligible coastal countries or use it in one
country. Unused allowance expires each period. The 13% annual rate was chosen
from the former Mannhardt medium category and is retained for this comparison.

The default allowance uses Chen et al.'s 100,000 tCO₂/year plant design.
At 1.5 t of olivine per tCO₂ and 90% uptime, this is
`100000 × 1.5 / (8760 × 0.90) ≈ 19.03 t olivine/h`. The one-plant allowance
is a rollout sensitivity. Section 4.2.6 of the European Commission/Ramboll
report describes early-stage ocean-based removal and uncertainty about
European deployment. [Chen et al., §5](https://doi.org/10.1021/jacs.6c13870) ·
[European Commission/Ramboll, §4.2.6](https://doi.org/10.2834/0004994)

To run a 50,000 tCO₂/year case, copy `data/models.yaml` and set this value in
the copy, then pass `--models_path` with the path to the copy.

```yaml
models:
  bcr_erw_oae_electrochemical_rollout:
    extends: bcr_erw_oae_electrochemical
    settings:
      electrochemical_oae:
        regional_rollout_tco2_per_year: 50000
```

The rollout uses the default `investment.use_diffusion_rates: true` and
requires `investment.use_inf_spillover_rate: true` for the regional-only
constraint. ZEN-garden 3.4.0 sums the scalar allowance over all model nodes,
including inland nodes, and excludes transport edges. Input generation
divides by the number of model nodes. Coastal eligibility is enforced
through the technology's capacity limit.

Run the small regional regression with
`python tests/integration/electrochemical_oae_smoke/check_rollout.py /tmp/rollout --solver-cli /path/to/zen-garden`
from the ZEN-Europe generation environment.

## Foundation scenario

Generate the four-pathway foundation on the 2026–2050 four-year grid.

```bash
zen-europe --model cdr_foundation_2034
```

`cdr_foundation_2034` inherits the hydrogen-reference variant with delayed
ERW documented below. It sets both OAE diffusion rates to `null` to select
their fitted thermal rates. The thermal proxy represents the build-out of the
integrated seawater mineralization plant, including site-specific mineral
handling and treatment. The system-wide market share allowance uses the
v2.12.1 fit.

Both OAE pathways first become eligible in 2034. Seawater mineralization
uses MW of hydrogen output and has zero independent build allowance.
Liming uses immediate uptake and the provisional allowance of two kiln
equivalents per four-year block. Use the foundation dataset's paired
`config.yaml` to solve with delayed ERW.

`cdr_foundation_2034_offshore_wind` inherits the foundation and changes
only `electrochemical_oae.diffusion_proxy` to `wind_offshore`. This uses the
same fit as conventional electrolysis and tests faster replication of the
electrolyzer equipment. Generate both variants with the same configuration
to compare deployment under the two proxies.

## Historical hydrogen-reference comparison with delayed ERW

```bash
zen-europe --model bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference_erw_delayed
```

For the immediate ERW comparison, use the same model name without
`_erw_delayed`. The selected variant enables delayed ERW and immediate
liming uptake. Both OAE pathways are first eligible in 2034. Liming uses the provisional
two-kiln allowance and the 13% annual `max_diffusion_rate` chosen for the
comparison. The historical olivine-reference parent
uses 4.5% for liming and a different seawater rollout. The archived matched
Euler pair (jobs 22831067 and 22831068) held liming diffusion fixed at 4.5%.

Seawater mineralization uses `hydrogen` as its `reference_carrier`.
Its capacity is measured in MW of hydrogen output. Inputs, removal and
costs use that same basis. With `capacity_addition_unbounded = 0`,
new capacity draws on earlier seawater builds and the native
`market_share_unbounded` applied to qualifying prior hydrogen capacity.
Archived runs used 2%; upstream v2.12.1 fits the common share from historical
capacity additions.
SMR and electrolysis can contribute, and seawater capacity can contribute
to their later limits. The default `electrochemical_oae.discharge_loss_fraction: 0`
is a ZEN-Europe assumption, not a measured site value or a default from
[Isometric's Electrolytic Seawater Mineralization protocol, §8.3.3](https://registry.isometric.com/protocol/electrolytic-seawater-mineralization/1.1).
Use the generated config and the solver setup
below for delayed ERW.

From the repository root, run the hydrogen-reference smoke check with
`PYTHONPATH=. python tests/integration/electrochemical_oae_smoke/check_hydrogen_reference.py /tmp/hydrogen-check --solver-cli /path/to/zen-garden`.

## Historical four-pathway comparison with a common OAE start

```bash
zen-europe --model bcr_erw_oae_electrochemical_rollout_2034
```

This variant inherits the olivine-based allowance from
`bcr_erw_oae_electrochemical_rollout` and moves seawater mineralization's
first eligible year from 2030 to 2034. Both pathways start with zero
existing capacity. With zero construction lead time, a new build can
operate in its investment period.

- **Kiln size.** Peggau's PFR kiln provides the 300 t quicklime/day
  nameplate benchmark. [Peggau operator](https://www.wietersdorfer.com/en/peggau/)
- **Regional allowance.** Two kiln equivalents per four calendar years is
  the comparison assumption for dedicated OAE capacity. At the existing
  hydration mass ratio of 74.1/56.08, this is 33.0332 t hydrated lime/h
  of regional nameplate. At 95% load it represents about 0.208 Mt
  quicklime/year. Carmeuse's approximately 0.20 Mt/year near-zero lime
  project provides industrial scale context. The model makes a separate
  assumption about capacity dedicated to OAE. [Carbon Hub CPT01 operator](https://www.carmeuse.com/eu-en/newsroom/global/holcim-romania-and-cinea-sign-grant-agreement-carbon-hub-cpt01)
- **Growth.** This comparison uses a 4.5% annual proxy based on the upper European hydrated-lime
  benchmark in the OceanNETs scenario summary, Table 1. Section 4.2
  describes a separate 5–7% expansion profile in the detailed analysis.
  ZEN-garden compounds the annual input to 19.25186% over four years
  or 9.2025% over two years. [OceanNETs D6.2](https://oceanrep.geomar.de/id/eprint/54584/7/OceanNetsDeliverable_6_2_v2.pdf)
- **Timing.** The common 2034 start is an assumption on the four-year
  comparison grid. Chen et al. describe a 2029 construction start for a
  first-of-a-kind seawater plant. The Romanian capture project targets
  operation at the end of 2031, and Strefler et al. allow ocean liming
  from 2035. [Chen et al., §5](https://doi.org/10.1021/jacs.6c13870) ·
  [CINEA factsheet](https://ec.europa.eu/assets/cinea/project_fiches/innovation_fund/101250955.pdf) ·
  [Strefler et al.](https://doi.org/10.1088/1748-9326/adf12c)

The `liming_oae` settings include `first_available_year`,
`rollout_kilns_per_four_years`, and `rollout_annual_diffusion_rate`.
The kiln allowance renews every period without banking and scales with the
interval. A two-year grid allows 16.5166 t hydrated lime/h. This uses the
same native regional constraint and all-node normalization as the
electrochemical rollout, with the default infinite knowledge spillover.

Liming variants route dry hydrate through a one-to-one, zero-cost
allocation to `hydrated_lime_for_application`. Both the allocation and
marine application reference this closed carrier. Production retains
`hydrated_lime` as its reference, so downstream service capacity supplies
zero kiln build allowance. Marine freight, diesel, removal credit,
national marine limits, production capture and geological storage follow the
existing pathway definitions.

**Synthetic-gas caveat.** Liming uses the baseline IPCC fuel-carbon factor for
captured fuel CO₂ from the pooled `natural_gas` carrier. Baseline `methanation`
uses a lower CO₂ input per MWh of synthetic gas than that convention implies.
If synthetic gas materially supplies CCS, capture can overstate the carbon
available from that fuel. Check methanation and gas-CCS dispatch before
interpreting storage results; the model does not track the origin of pooled gas.

## Solver setup for delayed uptake

Generate inputs in the ZEN-Europe environment. In the ZEN-garden 3.4.0
solver environment, install the shared plugin once.

```bash
python -m pip install ./plugins/zen_europe_delayed_uptake
```

For offline installation, build a wheel with
`python -m pip wheel --no-deps ./plugins/zen_europe_delayed_uptake`
and install it in the solver environment with
`python -m pip install --no-deps <wheel>`.

Solve with the generated dataset's own `config.yaml`, including when
generating with `--all`. Delayed uptake requires
`system.use_rolling_horizon: false`, 8,760 represented hours per modelled
year, and `solver.check_unit_consistency: true`.

ZEN-Europe sets direct credit to zero for each enabled pathway. The
solver weights spreading rates by operating hours and repeats the annual
amount for each calendar year in the investment block. It averages the
uptake from all cohorts over the receiving block and subtracts it once
from `carbon_emissions_technology_total`. Both plugins can share that
balance. To calculate cumulative uptake, multiply each saved rate by the
years in its block and sum. The final block represents one year.

## Delayed enhanced rock weathering

The selected hydrogen-reference variant enables delayed accounting with
`settings.basalt_erw.use_delayed_removal`. This setting configures both the
generated dataset and the solver plugin. The existing ERW land cap,
delivery, grinding, costs and operating emissions apply from the first
model year.

```bash
variant=bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference_erw_delayed
zen-europe --model "$variant"

# In the solver environment
dataset="data/created_models/$variant"
zen-garden --config "$dataset/config.yaml"
```

The 15°C-normalized Cobo and Guillén-Gosálbez field Base case gives
`q = 1 / 3.9779204604771325` tCO₂ per tonne and
`f = 3.9779204604771325 / 69.9062230049315` per year. These use H14 in
`3. LCIs subsequent years` and H14 in `2. LCIs year 0`. The 0.775
downstream factor is embedded in `q`. The supplement describes temperature
normalization in SE10–SE12, replenishment in SE14, and uptake and remaining
rock in SE16–SE21. [Cobo and Guillén-Gosálbez](https://doi.org/10.1021/acs.est.6c08993) ·
[Supplement](https://pubs.acs.org/doi/suppl/10.1021/acs.est.6c08993/suppl_file/es6c08993_si_001.pdf) ·
[Workbook](https://zenodo.org/records/19073284)

Beerling's field trial used four repeated annual applications of 50 t/ha.
Cobo inferred and temperature-normalized a weathering rate from the field
evidence. The model transfers the per-tonne response to its default
20 t/ha/year cap and extrapolates the remaining-rock curve beyond the
four-year field programme. [Beerling et al.](https://doi.org/10.1073/pnas.2319436121)

Basalt starts earning credit in the calendar year after spreading. Read
the annual rate from `basalt_removal_annual` in `variables.nc` and its unit
in `variables_units.h5`. Uptake beyond the horizon can be calculated with
the same curve and contributes zero to the solved emissions limits.

## Delayed ocean uptake from liming

`bcr_erw_oae_liming_delayed` inherits the immediate control `bcr_erw_oae`
and enables `settings.liming_oae.use_delayed_uptake`. Immediate ERW,
the marine capacity limits and the kiln with CCS are inherited. Each tonne
of dry hydrate spread still has a gross potential of 0.8908906882591094
tCO₂. Of that potential, 48.2673%, 24.2152%, 8.9799%, and 5.3981% count
in the application year and the next three years. Uptake continues after
spreading stops. The solve credits uptake through its final calendar year.

The single curve gives equal weight to the North Sea shelf, northern and
western Atlantic, and Biscay and Atlantic Iberia. Each source curve already
averages four seasons and uses uptake at month 180 as its denominator.
Later-season releases can reach calendar-year offset 15. The curve is an
Atlantic timing proxy for every eligible node, including Mediterranean,
Baltic and Black Sea coasts where the review found no representative
polygon. The underlying regional shares retain their signs. See the
[Atlas documentation](https://source.coop/cworthy/oae-efficiency-atlas/README.md),
[Zhou et al.](https://doi.org/10.1038/s41558-024-02179-9), and the
[ODC-By 1.0 licence](https://data.source.coop/cworthy/oae-efficiency-atlas/LICENSE.txt).

The model generator puts the weights and gross coefficient in the
dataset's `config.yaml`. For the extraction, source hashes and commands to
reproduce the weights, see
`data/raw_data/03-technology/oae_liming/atlas_review/README.md`.

```bash
zen-europe --model bcr_erw_oae
zen-europe --model bcr_erw_oae_liming_delayed

# In the solver environment
zen-garden --config data/created_models/bcr_erw_oae_liming_delayed/config.yaml
```

Read the regional uptake rate from `liming_oae_uptake_annual` in
`variables.nc` and its unit in `variables_units.h5`. Positive values
represent uptake.

Compare power `capacity_addition` for `lime_production_ccs` by investment
year and sum across `set_location` for Europe. For annual dry hydrate
spread, select `lime_ocean_application` and `hydrated_lime_for_application`
in `flow_conversion_input`. The historical pre-bridge input uses
`hydrated_lime`. Use `time_steps_year2operation` in the saved
`dict_all_sequence_time_steps.json` and weight each rate by its
`time_steps_operation_duration` from `parameters.nc`, then sum over steps
and nodes. Convert the saved unit to tonnes. For the immediate control,
multiply annual tonnes by 0.8908906882591094 to get annual ocean uptake.
