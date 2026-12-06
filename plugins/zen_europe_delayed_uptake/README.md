# Delayed CO₂ uptake plugins

ZEN-Europe writes a plugin entry for each pathway with delayed uptake enabled. Use the config inside the generated dataset when solving.

The `zen-europe-delayed-uptake` distribution installs the
`zen_europe_delayed_uptake` Python package with two solver entry points.

| Configuration entry | Source file | Uptake calculation |
| --- | --- | --- |
| `zen_europe_erw_timing` | `erw.py` | Remaining basalt weathering potential from the Cobo field-base curve |
| `zen_europe_liming_timing` | `liming.py` | Signed annual uptake shares from the Atlas timing curve |

ZEN-Europe sets direct credit to zero for each enabled pathway.
`schema.py` registers the uptake outputs, `calendar_uptake.py` maps
investment periods to calendar years, and `accounting.py` links spreading
to uptake and subtracts each enabled term once in the annual emissions balance.
The plugins require one full-horizon solve with 8,760 represented operating
hours per modelled year and `solver.check_unit_consistency: true`.

Install in the ZEN-garden 3.4.0 solver environment by running
`python -m pip install ./plugins/zen_europe_delayed_uptake` from the repository
root. The [CDR scenarios guide](../../docs/files/user_guide/cdr_scenarios.md)
gives run commands, sources and the names of the saved outputs.
Use only this distribution for the two entry points. An older
`zen-europe-erw-timing` distribution in the same environment can register
the same names and cause a duplicate-entry-point error.

To review the solver integration from the repository root, generate a
fixture in the ZEN-Europe environment and pass the path to the
ZEN-garden CLI in the environment where the plugin is installed.
The commands below require Gurobi with a working licence; the ERW
infeasibility case also uses HiGHS. `--solver-cli` selects the ZEN-garden
executable, not the solver backend.
The generators need source data, including the World Bank arable-land,
Marine Regions EEZ and ECB snapshots for offline runs. Use the existing
raw-data layout and see the [execution guide](../../docs/files/user_guide/execution.rst)
for source caching.

```bash
python tests/integration/erw_smoke/check_delayed.py /tmp/erw-review \
  --solver-cli /path/to/zen-garden
python tests/integration/oae_smoke/check_delayed_uptake.py /tmp/liming-review \
  --solver-cli /path/to/zen-garden
```
