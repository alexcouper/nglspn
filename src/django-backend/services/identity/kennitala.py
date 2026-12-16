WEIGHTS = (3, 2, 7, 6, 5, 4, 3, 2)
COMPANY_FIRST_DIGITS = frozenset("4567")


def is_personal_kennitala(value: str) -> bool:
    """Ten digits, a valid check digit, and a person's (not a company's)."""
    if len(value) != 10 or not value.isascii() or not value.isdigit():  # noqa: PLR2004
        return False
    if value[0] in COMPANY_FIRST_DIGITS:
        return False
    remainder = sum(int(d) * w for d, w in zip(value, WEIGHTS, strict=False)) % 11
    check = 0 if remainder == 0 else 11 - remainder
    return check != 10 and int(value[8]) == check  # noqa: PLR2004
