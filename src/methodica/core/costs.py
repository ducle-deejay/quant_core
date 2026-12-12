def money_amount(money):
    return float(str(money).split()[0].replace("_", ""))


def cost_per_contract(commission, slippage, multiplier):
    return money_amount(commission) + slippage * multiplier
