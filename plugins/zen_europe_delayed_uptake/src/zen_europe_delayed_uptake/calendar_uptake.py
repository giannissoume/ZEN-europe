"""Build calendar-year blocks for delayed uptake accounting."""


def calendar_blocks(
    first_year: int, optimized_years: int, interval: int
) -> list[range]:
    """Map periods to calendar years. The final period spans one year."""
    if optimized_years < 1 or interval < 1:
        raise ValueError(
            "Delayed uptake needs at least one year and a positive interval."
        )
    starts = range(first_year, first_year + optimized_years * interval, interval)
    ends = [*starts[1:], starts[-1] + 1]
    return [range(start, end) for start, end in zip(starts, ends, strict=True)]
