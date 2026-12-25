"""What ``traits.environment`` can say about a value besides where it was measured.

A marked value stays on file and on the line's page, but is not ranked with the rest.
"""

IN_HYBRIDS = "test hybrids"  # not a doubt: the average of hybrids made with the line
FROM_PLANTING = "counted from planting"  # days and heat units, where most sources count from emergence
START_UNCLEAR = "start of count unclear"
UNIT_UNCLEAR = "unit unclear, likely inches"
SEVERAL_LINES = "several lines in one patent, not told apart"
OTHER_SCALE = "rated on another scale"
DOUBTFUL = "doubtful, could not be confirmed"

NOT_RANKED = frozenset((FROM_PLANTING, START_UNCLEAR, UNIT_UNCLEAR, SEVERAL_LINES, OTHER_SCALE, DOUBTFUL))
