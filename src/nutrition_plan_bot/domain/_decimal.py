from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

_DOMAIN_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)


def domain_decimal_context(*values: Decimal):
    """Return an isolated, reproducible context for nutrition arithmetic."""
    context = _DOMAIN_CONTEXT.copy()
    context.prec = max(
        context.prec,
        sum(len(value.as_tuple().digits) + abs(value.as_tuple().exponent) for value in values) + 4,
    )
    return localcontext(context)
