"""Register one ZEN-garden schema handler for both timing entry points."""

from zen_garden.elements.conversion_technology.conversion_technology import (
    ConversionTechnology,
)
from zen_garden.elements.technology.constraints import (
    CarbonEmissionsTechnologyTotalConstraint,
)
from zen_garden.elements.technology.technology import Technology
from zen_garden.plugin_system.events import Event, EventPublisher

from .accounting import (
    DelayedTechnologyEmissionsConstraint,
    active_pathways,
    prepare_delayed_application,
)


@EventPublisher.register(Event.after_model_schema_creation)
def register_delayed_uptake(model_schema, **kwargs):
    """Register uptake outputs and update the annual technology emissions balance."""
    config = model_schema.config
    pathways = active_pathways(config.plugins)
    if not pathways:
        return
    if config.system.use_rolling_horizon:
        raise ValueError("Delayed uptake requires the full horizon in one solve.")
    if not config.solver.check_unit_consistency:
        raise ValueError(
            "Delayed uptake requires solver.check_unit_consistency: true "
            "to convert application flows to tonnes. Enable it in the solver config."
        )
    by_technology = {pathway.technology: pathway for pathway in pathways}
    for technology in by_technology:
        if technology not in config.system.set_conversion_technologies:
            raise ValueError(
                f"Delayed uptake requires the {technology} conversion technology."
            )
    if (
        model_schema.element_type_classes["Technology"] is not Technology
        or CarbonEmissionsTechnologyTotalConstraint not in Technology.constraints
        or model_schema.element_type_classes["ConversionTechnology"]
        is not ConversionTechnology
    ):
        raise RuntimeError(
            "Delayed uptake requires the ZEN-garden 3.4.0 technology schema."
        )

    def prepare_input_data(element):
        ConversionTechnology.prepare_input_data(element)
        if element.name in by_technology:
            prepare_delayed_application(element, by_technology[element.name])

    # Keep registry class names and replace only this schema's entries.
    model_schema.element_type_classes["ConversionTechnology"] = type(
        "ConversionTechnology",
        (ConversionTechnology,),
        {
            "prepare_input_data": prepare_input_data,
            "own_parameters": list(ConversionTechnology.own_parameters),
            "own_sets": list(ConversionTechnology.own_sets),
            "variables": ConversionTechnology.variables,
            "expressions": ConversionTechnology.expressions,
            "constraints": ConversionTechnology.constraints,
        },
    )
    # The registry uses the name Technology when resolving conversion elements.
    model_schema.element_type_classes["Technology"] = type(
        "Technology",
        (Technology,),
        {
            "own_parameters": list(Technology.own_parameters),
            "variables": [
                *Technology.variables,
                *(pathway.variable for pathway in pathways),
            ],
            "own_sets": list(Technology.own_sets),
            "expressions": list(Technology.expressions),
            "constraints": [
                DelayedTechnologyEmissionsConstraint
                if constraint is CarbonEmissionsTechnologyTotalConstraint
                else constraint
                for constraint in Technology.constraints
            ],
        },
    )
