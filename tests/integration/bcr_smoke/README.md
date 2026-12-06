# BCR smoke checks

Run from the repository root:

```sh
../.conda/zen-europe/bin/python tests/integration/bcr_smoke/build_and_run.py
```

Requires the generation environment, the sibling `zen-solve` environment, cached
source data, and Gurobi. Outputs are written beneath `outputs/`.

Uses production pyrolysis, biochar carrier, fuel allocation and soil application.
Synthetic boundaries import biomass, electricity, diesel and freight, demand
1 MW of coal-equivalent fuel, and accept oil/heat coproducts without revenue.
Existing capacity and diffusion are explicitly disabled in this single-year,
one-node accounting fixture; it does not validate deployment dynamics.

Checks mixed fuel/application allocation, zero application with fuel production,
disabled application retaining fuel, and infeasibility above the production land
ceiling. Saved results must contain the expected technologies/carriers and finite
selected flows. The checker verifies conservation, coproducts, diesel, freight,
no biochar import/export bypass, capital and annual operating charges, procurement
cost, gross removal and the complete net emissions balance. Independent financial
expectations use the DEA scenario mean and the cached ECB 2012–2025 inflation
factor (1.3175551998230455). A deliberate source-cache update requires rechecking it.

The fixture also forces BCR and ERW simultaneously to their independent land
ceilings, using the ERW production classes. The ERW co-application fixture
supplies `biochar_for_application` as a synthetic import. This BCR-owned case
instead produces biochar in `pyrolysis` and routes it through `biochar_to_application`.

## Diffusion regression

```sh
../.conda/zen-europe/bin/python tests/integration/bcr_smoke/demonstrate_diffusion.py
```

ZEN-garden groups the `market_share_unbounded` contribution by reference
carrier. Pyrolysis references `biochar`. The lossless allocation and soil
application reference `biochar_for_application`, which represents the same
material. This keeps idle soil-application capacity out of the pyrolysis
build allowance.

The two-period Swiss fixture forces zero soil application. All four cases
without existing pyrolysis are infeasible. With 1 MW of existing pyrolysis
and 50 MW of idle soil-service capacity, the model adds 0.4 MW of pyrolysis
for the later fuel demand. Results are saved in `outputs/diffusion/verified.json`.
