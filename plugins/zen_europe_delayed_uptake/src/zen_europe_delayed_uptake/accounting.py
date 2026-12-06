"""Credit delayed ERW and liming uptake in the annual technology emissions balance."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import xarray as xr
from zen_garden.model.component_types.constraint import GenericConstraint
from zen_garden.model.component_types.variable import GenericVariable

from . import erw, liming
from .calendar_uptake import calendar_blocks

HOURS_PER_YEAR = 8760


@dataclass(frozen=True)
class UptakePathway:
    """Connect an enabled timing plugin to its technology and output."""

    plugin: str
    technology: str
    carriers: tuple[str, ...]
    marker: str
    variable: type[GenericVariable]
    coefficients: Callable[[list[range], dict], list[list[float]]]


PATHWAYS = (
    UptakePathway(
        erw.PLUGIN_NAME,
        "basalt_application",
        ("ground_basalt",),
        "zen_europe_erw_plugin_required",
        erw.BasaltRemovalAnnual,
        erw.uptake_coefficients,
    ),
    UptakePathway(
        liming.PLUGIN_NAME,
        "lime_ocean_application",
        ("hydrated_lime_for_application", "hydrated_lime"),
        "zen_europe_liming_plugin_required",
        liming.LimingUptakeAnnual,
        liming.uptake_coefficients,
    ),
)


def active_pathways(plugins) -> tuple[UptakePathway, ...]:
    """Return the enabled pathways independently of entry-point order."""
    return tuple(pathway for pathway in PATHWAYS if pathway.plugin in plugins)


def prepare_delayed_application(element, pathway):
    """Check that the generated dataset disables the direct removal credit."""
    loader = element.element_data_loader
    attributes, _ = loader.get_attribute_dict("carbon_intensity_technology")
    intensity = attributes["carbon_intensity_technology"]
    if (
        intensity["default_value"] != 0
        or intensity["unit"] != f"{pathway.marker}/tproduct"
    ):
        raise ValueError(
            f"{pathway.technology} requires its generated dataset with zero direct "
            "credit. Use the config.yaml inside that dataset."
        )
    # Without the plugin, ordinary unit validation rejects this marker.
    loader.unit_converter.ureg.define(f"{pathway.marker} = metric_ton")


class DelayedTechnologyEmissionsConstraint(GenericConstraint):
    """Subtract delayed uptake from annual technology emissions."""

    @classmethod
    def build(cls, model_constructor):
        """Build one balance and link each uptake term to its application flow."""
        model = model_constructor.optimization_model
        config = model_constructor.config
        system = config.system
        duration = cls.get_year_time_step_duration_array(model_constructor)
        blocks = calendar_blocks(
            system.reference_year, system.optimized_years, system.interval_between_years
        )
        years = list(model.sets["set_years"])
        if system.use_rolling_horizon or years != list(range(len(blocks))):
            raise ValueError(
                "Delayed uptake requires a single horizon with complete modeled years."
            )
        represented_hours = duration.sum("set_time_steps_operation", skipna=False)
        if not np.allclose(represented_hours, HOURS_PER_YEAR, rtol=0, atol=1e-6):
            raise ValueError(
                "Delayed uptake requires 8760 represented operating hours per "
                "modeled year. Check the time-step durations and system time settings."
            )

        summed = (model.variables["carbon_emissions_technology"] * duration).sum(
            ["set_technologies", "set_location", "set_time_steps_operation"]
        )
        total = model.variables["carbon_emissions_technology_total"] - summed
        for pathway in active_pathways(config.plugins):
            uptake = model.variables[pathway.variable.name]
            expression = _annual_uptake(
                model_constructor, duration, blocks, years, pathway
            )
            model.add_constraint(
                f"constraint_{pathway.variable.name}", uptake == expression
            )
            total += uptake
        model.add_constraint("constraint_carbon_emissions_technology_total", total == 0)


def _annual_uptake(model_constructor, duration, blocks, years, pathway):
    """Use annual spreading and the timing curve to calculate uptake by period."""
    model = model_constructor.optimization_model
    tech = pathway.technology
    reference = model.sets["set_reference_carriers"][tech]
    if (
        len(reference) != 1
        or reference[0] not in pathway.carriers
        or reference[0] not in model.sets["set_input_carriers"][tech]
    ):
        raise ValueError(f"{tech} must reference its application input.")
    carrier = reference[0]
    intensity = model.parameters.carbon_intensity_technology.sel(set_technologies=tech)
    if not (intensity.fillna(0) == 0).all():
        raise ValueError(f"{tech} requires zero direct emissions intensity.")

    flow = model.variables["flow_conversion_input"].loc[tech, carrier, :, :]
    # Operating-step durations convert the spreading rate into annual tonnes.
    annual_mass = (flow * duration).sum(["set_nodes", "set_time_steps_operation"])
    cfg = model_constructor.config.plugins[pathway.plugin]
    coefficients = pathway.coefficients(blocks, cfg)
    weights = xr.DataArray(
        coefficients,
        coords={"set_years": years, "application_year": years},
        dims=["set_years", "application_year"],
    )
    units = model_constructor.model_schema.energy_system.unit_converter
    tonnes_applied = units.carrier_energy_quantities[carrier].to("tproduct").magnitude
    emissions_unit = units._get_base_unit_of_dimension("[mass]").units
    base_per_tco2 = units.ureg.Quantity(1, "metric_ton").to(emissions_unit).magnitude
    return (weights * annual_mass.rename({"set_years": "application_year"})).sum(
        "application_year"
    ) * float(tonnes_applied * base_per_tco2)
