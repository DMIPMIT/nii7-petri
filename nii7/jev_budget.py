"""Local budget helpers for the pinned typesafe/jev-1.14 catalog model.

Pure stdlib helpers (no network, no files): validate a public model
catalog payload and compute conservative prepaid reservations, then
settle actual usage against the quoted rate. All monetary math uses
Decimal with CEIL rounding at microRUB granularity so the reserve is
never rounded down.
"""

from decimal import Decimal, InvalidOperation, ROUND_CEILING

MODEL_ID = 'typesafe/jev-1.14'
MAX_CONTEXT = 1048576
MICRORUB_PER_RUB = 1000000
SAFETY_FACTOR = 2  # conservative 2x margin on every estimate

_KNOWN_FEES = ('prompt', 'completion')


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_price(value, field):
    """Parse a catalog price into a Decimal; raise ValueError if malformed."""
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('invalid %s price: %r' % (field, value)) from exc
    if not price.is_finite():
        raise ValueError('%s price must be finite: %r' % (field, value))
    return price


def _canonical_rate(price):
    # Plain decimal string, no exponent, no trailing zeros.
    return format(price.normalize(), 'f')


def _ceil_microrub(rub_amount):
    return int((rub_amount * MICRORUB_PER_RUB).to_integral_value(
        rounding=ROUND_CEILING))


def quote_catalog(data):
    """Validate a catalog payload and return (reserved_microrub, rate, context).

    reserved_microrub is CEIL(2 * full_context * prompt_price * 1e6).
    rate is the canonical prompt price string in RUB/token.
    Raises ValueError for any missing/malformed/unsafe field.
    """
    try:
        models = data['data']
    except (TypeError, KeyError) as exc:
        raise ValueError('catalog data missing "data" list') from exc
    if not isinstance(models, list):
        raise ValueError('catalog "data" must be a list')

    matches = []
    for entry in models:
        if isinstance(entry, dict) and entry.get('id') == MODEL_ID:
            matches.append(entry)
    if len(matches) != 1:
        raise ValueError('expected exactly one %s entry, found %d'
                         % (MODEL_ID, len(matches)))
    model = matches[0]

    context = model.get('context_length')
    if not _is_int(context) or not 1 <= context <= MAX_CONTEXT:
        raise ValueError('context_length must be int in 1..%d, got %r'
                         % (MAX_CONTEXT, context))

    pricing = model.get('pricing')
    if not isinstance(pricing, dict):
        raise ValueError('pricing must be a dict')
    if 'prompt' not in pricing or 'completion' not in pricing:
        raise ValueError('pricing must include prompt and completion')

    prompt_price = _parse_price(pricing['prompt'], 'prompt')
    if prompt_price <= 0:
        raise ValueError('prompt price must be positive')
    completion_price = _parse_price(pricing['completion'], 'completion')
    if completion_price != 0:
        raise ValueError('completion price must be zero')

    for fee_name, fee_value in pricing.items():
        if fee_name in _KNOWN_FEES:
            continue
        if _parse_price(fee_value, fee_name) != 0:
            raise ValueError('unknown nonzero fee: %r' % (fee_name,))

    units = model.get('pricing_units')
    if not isinstance(units, dict):
        raise ValueError('pricing_units must be a dict')
    if units.get('prompt') != 'token' or units.get('completion') != 'token':
        raise ValueError('pricing_units for prompt/completion must be token')

    reserve = _ceil_microrub(SAFETY_FACTOR * context * prompt_price)
    return reserve, _canonical_rate(prompt_price), context


def settle_usage(usage, rate, context):
    """Settle actual usage to CEIL(2 * input_tokens * rate * 1e6) microRUB.

    Returns None for unknown or malformed usage so the caller keeps the
    full reserve. Never raises.
    """
    try:
        if not isinstance(usage, dict):
            return None
        if not _is_int(context) or context < 1:
            return None

        input_tokens = usage.get('input_tokens')
        if not _is_int(input_tokens) or not 0 <= input_tokens <= context:
            return None

        if 'output_tokens' in usage:
            output_tokens = usage['output_tokens']
            if not _is_int(output_tokens) or not 0 <= output_tokens <= context:
                return None
        # completion is free; only input tokens are billed.

        price = Decimal(str(rate))
        if not price.is_finite() or price < 0:
            return None

        return _ceil_microrub(SAFETY_FACTOR * input_tokens * price)
    except (InvalidOperation, ValueError, TypeError, ArithmeticError):
        return None
