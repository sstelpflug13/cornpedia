"""How a line's relative maturity is shown. An estimate is never shown without saying so."""

from __future__ import annotations

from typing import Mapping, Optional, Tuple

BASIS = {"number": "Printed", "range": "Middle of printed range", "word": "From a printed word"}


def _has(value) -> bool:
    return value is not None and value == value  # NaN from a table is not a value


def best(line: Mapping) -> Tuple[Optional[float], str]:
    """The value to use and what it rests on: printed number, estimate, then printed range or word."""
    printed, basis, estimate = line.get("maturity_rm"), line.get("maturity_basis"), line.get("maturity_est")
    if _has(printed) and not (basis in ("word", "range") and _has(estimate)):
        return float(printed), BASIS.get(basis, "Printed")
    if _has(estimate):
        n = int(line["maturity_est_n"])
        if line["maturity_est_from"] == "parents":
            return float(estimate), "Estimated from both parents"
        return float(estimate), "Estimated from {} hybrid{}".format(n, "" if n == 1 else "s")
    return None, ""


COLUMNS = ("maturity_raw", "maturity_rm", "maturity_basis", "maturity_est", "maturity_est_from",
           "maturity_est_n", "maturity_est_low", "maturity_est_high")


def approximate(line: Mapping) -> bool:
    return best(line)[1][:9] in ("Estimated", "From a pr")


def short(line: Mapping) -> str:
    """Such as 111, or ≈111 for an estimate. Printed text stands in where it gives no one number."""
    value = best(line)[0]
    if value is None:
        return str(line.get("maturity_raw") or "—")
    if best(line)[1] == BASIS["range"]:
        return str(line.get("maturity_raw") or "{:g}".format(value))
    return "≈{:.0f}".format(value) if approximate(line) else "{:g}".format(value)


def explain(line: Mapping) -> str:
    """One sentence on where the number comes from, for beside it or on hover."""
    value, basis = best(line)
    printed = line.get("maturity_raw")
    if value is None:
        return ("Shown as printed. The range is too wide or too late to stand for one number." if printed
                else "No relative maturity is printed for this line, and its hybrids and parents give none.")
    if basis.startswith("Estimated"):
        said = " Its record says only “{}”.".format(printed) if printed else " None is printed for the line itself."
        return "{}, {:.0f} to {:.0f} days.{}".format(basis, line["maturity_est_low"], line["maturity_est_high"], said)
    if basis == BASIS["word"]:
        return "Its record says only “{}”. The number is a usual value for that word.".format(printed)
    if basis == BASIS["range"]:
        return "Printed as a range. Filters use its middle, {:g}.".format(value)
    return "Printed in its patent or certificate."
