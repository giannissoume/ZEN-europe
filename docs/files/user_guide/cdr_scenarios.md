# CDR model variants and delayed uptake

Generate a final report variant with `zen-europe --model S0` through
`zen-europe --model S5`. The variants use 50 operating steps and two-year
investment intervals from 2026 to 2050. The default solver configuration
uses Gurobi barrier without crossover and exports parameters and duals.

| Variant | Pathways added to the preceding case |
| --- | --- |
| `S0` | Reference case with DACCS, BECCS and biochar-to-hard-coal substitution |
| `S1` | Biochar soil application |
| `S2` | Basalt ERW with immediate credit |
| `S3` | Delayed ERW uptake replaces immediate credit |
| `S4` | Delayed liming with limestone-reference rollout |
| `S5` | Hydrogen-reference seawater mineralization with rollout |

Both marine pathways can first build in 2034. They use 13% annual diffusion,
zero fixed capacity-addition allowance and the shared 2% market-share
parameter. For variant inheritance and solver sensitivities, see
[Tutorials 5 and 6](tutorials.rst).

The historical examples below use the original four-year configuration and
variant definitions preserved in `tests/fixtures/legacy/`. The legacy
configuration automatically loads its sibling models file. Consult the
generated element `sources.md` for assumptions, derivations and source notes.

## Report sensitivity batch

`data/cdr_sensitivities.yaml` records the first batch of twelve cases. Each
case varies one input assumption or one linked cost package relative to its
report parent. The preparation script stages copies of the checksum-verified
parent datasets from the semester project’s `euler-runs-report/` directory.
It writes solver overlays to `scenarios.yaml` in each staged dataset and
records their zero-based ZEN-garden indices in `cases.tsv`.

The S3 weathering variants select separate paired solver configurations
because the annual uptake fraction belongs to the ERW plugin configuration.
The annual fraction is `1 − (1 − reference_fraction)^multiplier`. The eventual
uptake per tonne and first-year lag are unchanged. The S5 start-year case
replaces only the capacity-limit series of `seawater_mineralization`, applying
the same coastal mask from 2038.

From the semester project root, use the ZEN-garden Python environment:

```bash
python ZEN-europe/scripts/cdr_sensitivities/prepare.py euler-runs-report/sensitivities-50x2
for parent in S1 S3 S4 S5; do
  python ZEN-europe/scripts/cdr_sensitivities/verify.py euler-runs-report/sensitivities-50x2 "$parent"
done
```

The output directory must be new. Set your Euler login, Slurm account and
verified solver batch in a local `euler.env` beside the staged `submit.sh`.
Copy `euler.env.example` for the variable names, or export the three variables
before running the launcher. The solver batch name is relative to
`~/zen-runs/` on Euler. The local settings file is excluded from the transfer.

Once all checks pass, the staged `submit.sh` uploads the batch and submits
all twelve tasks in one Slurm array. The runner uses `cases.tsv` to select
the parent dataset, paired solver configuration and `--job_index` for each
task. It reuses the verified Euler
solver environment and allocates 16 CPUs and 320 GB per task. Each task
writes to its own result directory and checks the saved variables, parameters
and duals before reporting success.

### Electrochemical removal-credit follow-up

`data/cdr_credit_loss.yaml` defines a separate S5 case with
`electrochemical_oae.discharge_loss_fraction: 0.20`. The preparation script
evaluates this setting through ZEN-Europe and stages only the resulting carbon
intensity as an overlay on the frozen S5 dataset. It checks that the coefficient
is 80% of the original credit on the hydrogen-output basis.

```bash
# Prepare using the ZEN-Europe Python environment.
python ZEN-europe/scripts/cdr_sensitivities/prepare.py \
  euler-runs-report/s5-credit-loss-50x2 --plan ZEN-europe/data/cdr_credit_loss.yaml
# Verify using the ZEN-garden Python environment.
python ZEN-europe/scripts/cdr_sensitivities/verify.py \
  euler-runs-report/s5-credit-loss-50x2 S5
```

The launcher submits only the listed follow-up task. Configure its local
`euler.env` as for the first batch.

### Second report sensitivity batch

`data/cdr_sensitivities_batch2.yaml` defines eight cases against the
checksum-verified report parents.

| Parent | Cases |
| --- | --- |
| S3 | 3× weathering at the reference eligible arable area, and 4× weathering with 50% eligible area. Both retain the reference application rate per hectare. |
| S4 | First availability in 2038 for both lime production and ocean application, and 25% of the reference eligible marine area in a separate case. |
| S5 | Independent shared olivine caps of 8.4, 30 and 60 Mt/year, plus a separate case with zero credited removal and uncapped feedstock. |

The 8.4 Mt/year case uses the historical **global** commercial production
estimate as a scale benchmark for European plant throughput. The 30 and
60 Mt/year cases use exploratory ceilings. All capped cases retain the
reference removal coefficient.

To recreate the batch, set `PLUGIN_WHEEL` to the tested wheel that includes
the shared cap and `PLUGIN_REVISION` to its source commit. The preparation
script records the revision and wheel checksum in `provenance.yaml`.

```bash
# Prepare in the ZEN-Europe environment from the semester project root.
python ZEN-europe/scripts/cdr_sensitivities/prepare.py \
  euler-runs-report/second-batch-50x2 \
  --plan ZEN-europe/data/cdr_sensitivities_batch2.yaml \
  --plugin-wheel "$PLUGIN_WHEEL" --plugin-revision "$PLUGIN_REVISION"

# Verify in a ZEN-garden environment with that wheel installed.
for parent in S3 S4 S5; do
  python ZEN-europe/scripts/cdr_sensitivities/verify.py \
    euler-runs-report/second-batch-50x2 "$parent"
done
```

The output directory must be new. The staged launcher uses Euler scratch
and installs the supplied wheel into a copy of the verified solver
environment. The runner checks the exported cap dual and annual European
olivine consumption for the capped cases.

## Defaults for new OAE variants

For new variants that use the defaults, both OAE pathways are first eligible
in 2034. Seawater mineralization uses `reference_carrier = hydrogen` and
`capacity_addition_unbounded = 0`. Liming uses a 13% annual
`max_diffusion_rate` when a rollout is enabled.

The historical standalone variants retain their original start and rollout settings. The cement
sector owns the shared limestone carrier described below, and liming requires
cement. Archived inputs and results retain their original bases.

## Historical olivine-reference rollout

Generate `bcr_erw_oae_electrochemical_rollout` with the legacy configuration. It inherits
`bcr_erw_oae_electrochemical`, the comparison without a dedicated
electrochemical rollout. The coastal capacity limits still apply.

The sensitivity provides one shared allowance per four-year investment period
from 2030, plus the native diffusion term from earlier builds. The optimizer
can split the allowance among eligible coastal countries or use it in one
country. Unused allowance expires each period. The 13% annual medium-category
rate from `TechnologyDiffusionMannhardt`, also used for baseline electrolysis,
is an engineering proxy for this pathway.

The default allowance uses Chen et al.'s 100,000 tCO₂/year plant design.
At 1.5 t of olivine per tCO₂ and 90% uptime, this is
`100000 × 1.5 / (8760 × 0.90) ≈ 19.03 t olivine/h`. The one-plant allowance
is a rollout sensitivity. Section 4.2.6 of the European Commission/Ramboll
report describes early-stage ocean-based removal and uncertainty about
European deployment. [Chen et al., §5](https://doi.org/10.1021/jacs.6c13870) ·
[European Commission/Ramboll, §4.2.6](https://doi.org/10.2834/0004994)

To run a 50,000 tCO₂/year case, copy `tests/fixtures/legacy/models.yaml` and set this value in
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

## Four pathways with hydrogen-reference rollout and delayed ERW

```bash
zen-europe --config_path tests/fixtures/legacy/zen_europe_config.yaml \
  --model bcr_erw_oae_electrochemical_rollout_2034_hydrogen_reference_erw_delayed
```

For the immediate ERW comparison, use the same model name without
`_erw_delayed`. The selected variant enables delayed ERW and immediate
liming uptake. Both OAE pathways are first eligible in 2034. Liming uses
the shared limestone market and 13% annual `max_diffusion_rate`, the medium category
used for baseline electrolysis. The historical olivine-reference parent
uses 4.5% for liming and a different seawater rollout. The archived matched
Euler pair (jobs 22831067 and 22831068) held liming diffusion fixed at 4.5%
with the old hydrate-reference kiln. Job 22831068 is the hydrogen-market
precedent, not a shared-limestone run.

Seawater mineralization uses `hydrogen` as its `reference_carrier`.
Its capacity is measured in MW of hydrogen output. Inputs, removal and
costs use that same basis. With `capacity_addition_unbounded = 0`,
new capacity draws on earlier seawater builds and the native
`market_share_unbounded` of 2% of qualifying prior hydrogen capacity.
SMR and electrolysis can contribute, and seawater capacity can contribute
to their later limits. The default `electrochemical_oae.discharge_loss_fraction: 0`
is a ZEN-Europe assumption, not a measured site value or a default from
[Isometric's Electrolytic Seawater Mineralization protocol, §8.3.3](https://registry.isometric.com/protocol/electrolytic-seawater-mineralization/1.1).
Use the generated config and the solver setup
below for delayed ERW.

From the repository root, run the hydrogen-reference smoke check with
`PYTHONPATH=. python tests/integration/electrochemical_oae_smoke/check_hydrogen_reference.py /tmp/hydrogen-check --solver-cli /path/to/zen-garden`.

### Shared limestone: deployment and cost

`cement_kiln` still makes clinker and `lime_production_ccs` still makes dry
hydrated lime with capture. Both are conversion technologies whose capacity
is now measured in **t limestone input/h**. Cement owns the limestone carrier;
liming requires the cement sector and shares that procurement and a deployment
benchmark, not equipment or intermediates: there is no quicklime transfer or
capacity conversion between plants.

With infinite knowledge spillover the native regional liming bound includes
2% (`market_share_unbounded`) of qualifying **previous** cement capacity
across all model nodes, plus diffusion from earlier liming builds. The 13%
annual rate compounds to 63.0474% over four years; older liming knowledge
depreciates under the existing system setting. Current-period cement builds,
fuel retrofits, hydrate allocation and marine service do not seed the kiln.
Cement has no diffusion limit and no new initial stock: the kiln still starts
at zero, and endogenous cement builds can contribute in subsequent periods.
The allowance can be used only at eligible coastal nodes from 2034.

The historical hydrogen-reference ERW comparison uses
`liming_oae.rollout_kilns_per_four_years: 0`, as do report variants S4 and S5.
This zero turns off **only the fixed allowance**. Override it with `2` in a
copy passed via `--models_path` to add `2 × 300 / 24 × 1.94 = 48.5`
t limestone/h per four years across the model (24.25 on a two-year grid).
This is the same physical two-kiln allowance as 33.0332 t dry hydrate/h,
not an extra 48.5 per country. `null`, unlike zero, does not impose a
liming rollout constraint. No change to global run defaults is needed.

For cement, [CEMCAP D4.6, Table 3.1](https://doi.org/10.5281/zenodo.2597091)
gives 1.60 t raw meal/t clinker. Applying the reference raw meal's 78% CaCO₃
from [CEMCAP D4.2, Table 3.1](https://doi.org/10.5281/zenodo.1150320)
gives **1.248 t modeled limestone/t clinker**, a carbonate-based proxy
without a separate grade correction. This does not replace the existing
process-CO₂ factor. For lime, Mitraki's 1.94 t limestone/t quicklime and
the 74.1/56.08 hydration ratio give 1.4682213 t limestone/t dry hydrate.

Both kilns pay the existing liming procurement assumption once, through
`limestone.price_import`: €20/t in 2025 euros, unlimited imports and no
upstream quarry, preparation or delivery inventory. The single price
setting remains `liming_oae.limestone_euro_per_t` (in `utility_price_year`
euros), **including for cement-only scenarios**. Mitraki's €0.02/kg
informed the liming assumption; [Cormos (2022), *Fuel* 320, 123907,
Table 4](https://doi.org/10.1016/j.fuel.2022.123907) is a cement-model
precedent, not an independent price or a second charge.

Only the estimated limestone component leaves the original cement variable
OPEX. Apply the Nordic limestone/raw-material **cost share** of 4.20/9.20
([Rootzén and Johnsson, Table 4](https://doi.org/10.1080/14693062.2016.1191007))
to the €5/t clinker raw-meal line in CEMCAP D4.6 Table 3.5. Convert both
the original €6.875/t and that deduction from 2014 euros with the normal
ECB factor before rebasing to limestone input. In 2025 euros per tonne
clinker: €8.72 − €2.90 + €24.96 ≈ **€30.78** before separately priced
energy. Other raw materials remain in the residual €5.82/t; the kiln's
CAPEX, fixed O&M and retrofit relationships are unchanged per tonne of clinker.

## Historical four-pathway comparison with a common OAE start

```bash
zen-europe --config_path tests/fixtures/legacy/zen_europe_config.yaml \
  --model bcr_erw_oae_electrochemical_rollout_2034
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
interval. The historical two-year allowance of 16.5166 t hydrated lime/h
is 24.25 t limestone/h in newly generated inputs. This uses the
same native regional constraint and all-node normalization as the
electrochemical rollout, with the default infinite knowledge spillover.

Liming variants route dry hydrate through a one-to-one, zero-cost
allocation to `hydrated_lime_for_application`. Both the allocation and
marine application reference this closed carrier. Previously production
referenced `hydrated_lime`; it now references `limestone`. In both designs
downstream service capacity supplies zero kiln build allowance. Marine freight, diesel, removal credit,
national marine limits, production capture and geological storage follow the
existing pathway definitions.

**Synthetic-gas caveat.** Liming uses the baseline IPCC fuel-carbon factor for
captured fuel CO₂ from the pooled `natural_gas` carrier. Baseline `methanation`
uses a lower CO₂ input per MWh of synthetic gas than that convention implies.
If synthetic gas materially supplies CCS, capture can overstate the carbon
available from that fuel. Check methanation and gas-CCS dispatch before
interpreting storage results; the model does not track the origin of pooled gas.

## Solver setup for delayed uptake

Generate inputs in the ZEN-Europe environment. Install the root package of
the ZEN-garden-plugins fork in the solver environment. The
`delayed-uptake` extra selects ZEN-garden 3.4.0. The same config keys work
with generated and archived datasets. If either standalone package
(`zen-europe-delayed-uptake` or `zen-europe-erw-timing`) is installed,
uninstall it first so each plugin is registered once.

```bash
delayed_uptake='zen-garden-plugins[delayed-uptake] @ git+https://github.com/giannissoume/ZEN-garden-plugins.git@40bf51ec326af2dc3ba9ffba8ceb40073617ac70'
python -m pip install "$delayed_uptake"
```

For an offline solver environment with ZEN-garden 3.4.0, run
`python -m pip wheel --no-deps "$delayed_uptake"` on a machine with network
access. Transfer the resulting wheel and install it in the solver environment
with `python -m pip install --no-deps <wheel>`.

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
zen-europe --config_path tests/fixtures/legacy/zen_europe_config.yaml \
  --model "$variant"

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

Immediate ERW defaults to the same total credit `q` at spreading
(`settings.basalt_erw.immediate_removal_basis: cobo_potential`), so the
immediate and delayed cases differ only in timing. Set
`immediate_removal_basis: beerling_field` to restore the former Beerling
times 0.775 sensitivity credit of 0.0406875 tCO₂/t.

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
zen-europe --config_path tests/fixtures/legacy/zen_europe_config.yaml \
  --model bcr_erw_oae
zen-europe --config_path tests/fixtures/legacy/zen_europe_config.yaml \
  --model bcr_erw_oae_liming_delayed

# In the solver environment
zen-garden --config data/created_models/bcr_erw_oae_liming_delayed/config.yaml
```

Read the regional uptake rate from `liming_oae_uptake_annual` in
`variables.nc` and its unit in `variables_units.h5`. Positive values
represent uptake.

Compare power `capacity_addition` for `lime_production_ccs` by investment
year and sum across `set_location` for Europe. Convert saved mass units to
t/h and divide new limestone-reference additions by 1.4682213 to compare
with archived hydrate-reference capacity. For annual dry hydrate
spread, select `lime_ocean_application` and `hydrated_lime_for_application`
in `flow_conversion_input`. The historical pre-bridge input uses
`hydrated_lime`. Use `time_steps_year2operation` in the saved
`dict_all_sequence_time_steps.json` and weight each rate by its
`time_steps_operation_duration` from `parameters.nc`, then sum over steps
and nodes. Convert the saved unit to tonnes. For the immediate control,
multiply annual tonnes by 0.8908906882591094 to get annual ocean uptake.

## Shared olivine cap

Set `settings.electrochemical_oae.use_olivine_cap: true` to activate the
shared cap. Without an override, ZEN-Europe reads **8.4 Mt/year** from the
commercial olivine benchmark dataset (estimated 2017 world production,
including olivine-bearing rock, [De Marco et al.](https://doi.org/10.1088/1748-9326/ad4efb)).
Set `olivine_cap_mt_per_year` in the same settings category for an explicit
ceiling. Ordinary runs leave the switch disabled.

The generated solver config records the resolved ceiling in tonnes per year
and its basis. Install the plugin wheel that provides
`zen_europe_olivine_cap`. It adds one limit per representative operating
year to the total olivine consumed by seawater mineralization across all
nodes, weighting each operating step by its duration. The cap applies to
throughput and does not change the plant coefficients or rollout. In the
report run, the RHS uses kilotonnes per year. The exported dual
`constraint_olivine_use_annual` is the discounted objective derivative
with respect to that RHS, so divide by 1,000 to convert the denominator
to tonnes. A binding upper limit normally has a nonpositive dual in
the cost minimization.
