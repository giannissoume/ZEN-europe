# Liming OAE functionality check

Run with the generation environment's Python:

```sh
python tests/integration/oae_smoke/build_and_run.py
```

The fixture uses production OAE elements and coastal limits, with synthetic
energy and freight supply and a simplified carbon-storage outlet. It checks
costs and the emissions balance for active and disabled application, fossil
and synthetic gas, a zero-carbon gas proxy, unavailable storage, inland
deployment, and exceeding the marine ceiling. It also checks capacity limits
before interpreting masked flows as zero. Outputs and logs are in `outputs/`.

Capture follows the baseline CCS fuel-carbon convention. The synthetic-gas
case checks that convention in the balance. See the
[CDR guide](../../../docs/files/user_guide/cdr_scenarios.md) for its limitation.

## Common-start rollout

```sh
python tests/integration/oae_smoke/check_rollout.py /tmp/oae-rollout
```

The small CLI cases use two or three countries, the production pathway
inputs, priced service imports and a synthetic storage outlet. The cases
check the 2030 parent, the 2034 comparison, four- and two-year diffusion,
a delayed first build, the shared allowance and the inland limit.
Kiln additions are measured in t limestone/h and application in t hydrate/h.
A counterfactual case adds a mock 1:1 limestone input to marine application
and makes it the reference to expose the capacity leak. In the actual
configuration, 200 t/h of idle downstream capacity contributes nothing to the
kiln's allowance. Saved outputs check the actual idle flow and
subsequent kiln addition, as well as costs and the emissions balance.

The historical semester-project [shared-limestone check](../../../../reviews/shared_limestone/README.md)
exercises cement's contribution and the zero/two-kiln sensitivity at 13% on the earlier model.

## Delayed ocean uptake

Use the liming smoke command in the
[plugin guide](https://github.com/giannissoume/ZEN-garden-plugins/blob/40bf51ec326af2dc3ba9ffba8ceb40073617ac70/docs/files/available_plugins/delayed_uptake/delayed_uptake.rst).

The cases verify elapsed-year uptake with unequal operating-step durations,
four- and two-year investment grids, the shortened final block, uptake after
spreading stops, zero spreading, and first spreading in the final year.
The fixture checks kiln emissions, capture, storage, the direct hydrated lime
carrier, and both delayed uptake entry points in the same annual and
cumulative emissions balances.
