"""Which recorded colours can be the same vehicle's (plan 4c, spec section 6)."""

from .enums import ColorName

#: Neighbours a camera swaps with the light; every other colour matches only itself.
COMPATIBLE_COLOURS = (
    frozenset({ColorName.WHITE, ColorName.SILVER}),
    frozenset({ColorName.SILVER, ColorName.GREY}),
    frozenset({ColorName.GREY, ColorName.BLACK}),
)


def colours_compatible(a: ColorName, b: ColorName) -> bool:
    return a == b or frozenset({a, b}) in COMPATIBLE_COLOURS
