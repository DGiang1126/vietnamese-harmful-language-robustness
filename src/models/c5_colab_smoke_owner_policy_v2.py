"""Owner-confirmed V2 access policy, separate from full-training authorization."""


def owner_allowed(strategy_owners, strategy, mode, owner):
    if strategy not in strategy_owners:
        return False
    if owner == strategy_owners[strategy]:
        return True
    return owner == "Giang" and mode in ("preflight", "smoke")
