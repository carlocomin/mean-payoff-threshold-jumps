"""Formatting shared by the benchmark tables."""


def bold_best(cells, *, higher_is_better=False):
    """Bold all best entries at the printed precision, ignoring missing data."""
    numbers = [float(cell) for cell in cells if cell != "---"]
    if not numbers:
        return cells
    best = max(numbers) if higher_is_better else min(numbers)
    return [
        rf"\textbf{{{cell}}}" if cell != "---" and float(cell) == best else cell
        for cell in cells
    ]
