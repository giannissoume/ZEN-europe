"""Cement-only normalization to the shared kiln-ready limestone carrier."""

from zen_creator import MetaData

# These are mass fractions/ratios, not a quarry grade or a measure of cost.
RAW_MEAL_T_PER_T_CLINKER = 1.60  # CEMCAP D4.6 Table 3.1; Voldsund et al. 2019, Table 1
CARBONATE_FRACTION_RAW_MEAL = 0.78  # CEMCAP D4.2, Table 3.1
LIMESTONE_T_PER_T_CLINKER = RAW_MEAL_T_PER_T_CLINKER * CARBONATE_FRACTION_RAW_MEAL

# Apply the Nordic *cost* share to the CEMCAP raw meal line, not to total VOM.
RAW_MEAL_EUR2014_PER_T_CLINKER = 5.0  # CEMCAP D4.6 Table 3.5; Gardarsdottir et al. 2019, Table 4
LIMESTONE_SHARE_RAW_MATERIAL_COST = 4.20 / 9.20  # Rootzén & Johnsson, Table 4
EMBEDDED_LIMESTONE_EUR2014_PER_T_CLINKER = (
    RAW_MEAL_EUR2014_PER_T_CLINKER * LIMESTONE_SHARE_RAW_MATERIAL_COST
)

CEMCAP_D46 = MetaData(
    name="cemcap_d46",
    title="CEMCAP comparative techno-economic analysis of CO2 capture in cement plants",
    author=["Voldsund et al."],
    publication="CEMCAP Deliverable D4.6",
    publication_year=2019,
    doi="10.5281/zenodo.2597091",
    note="Tables 3.1 (raw meal/clinker) and 3.5 (raw meal cost, 2014 euros).",
)
CEMCAP_D42 = MetaData(
    name="cemcap_d42",
    title=(
        "Design and performance of CEMCAP cement plant with MEA post combustion capture"
    ),
    author=["Anantharaman et al."],
    publication="CEMCAP Deliverable D4.2",
    publication_year=2016,
    doi="10.5281/zenodo.1150320",
    note="Table 3.1: 78.0 wt% CaCO3 in raw meal. No separate grade adjustment.",
)
NORDIC_RAW_MATERIAL_COST = MetaData(
    name="rootzen_johnsson",
    title="Managing the costs of CO2 abatement in the cement industry",
    author=["Johan Rootzén", "Filip Johnsson"],
    publication="Climate Policy",
    publication_year=2017,
    doi="10.1080/14693062.2016.1191007",
    note="Table 4: Nordic limestone / total raw material costs (4.20/9.20).",
)
CEMCAP_ENERGIES_PART1 = MetaData(
    name="voldsund_2019_cemcap_part1",
    title=(
        "Comparison of Technologies for CO2 Capture from Cement Production"
        " - Part 1: Technical Evaluation"
    ),
    author=["Voldsund et al."],
    publication="Energies 12(3), 559",
    publication_year=2019,
    doi="10.3390/en12030559",
    note=(
        "Peer-reviewed, open-access version of the CEMCAP reference plant. "
        "Table 1: raw meal/clinker factor 1.6."
    ),
)
CEMCAP_ENERGIES_PART2 = MetaData(
    name="gardarsdottir_2019_cemcap_part2",
    title=(
        "Comparison of Technologies for CO2 Capture from Cement Production"
        " - Part 2: Cost Analysis"
    ),
    author=["Gardarsdottir et al."],
    publication="Energies 12(3), 542",
    publication_year=2019,
    doi="10.3390/en12030542",
    note=(
        "Peer-reviewed, open-access version of the CEMCAP cost basis. "
        "Table 4: raw meal price 5 EUR2014 per tonne of clinker."
    ),
)
LIMESTONE_BASIS_SOURCES = {
    source.name: source
    for source in (
        CEMCAP_D46,
        CEMCAP_D42,
        CEMCAP_ENERGIES_PART1,
        CEMCAP_ENERGIES_PART2,
    )
}
