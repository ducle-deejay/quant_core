def money_amount(money):
    return float(str(money).split()[0].replace("_", ""))


def cost_per_contract(commission, slippage, multiplier, market, close=None):
    if market.fee_basis == "notional":
        return money_amount(commission) * close * multiplier + slippage * multiplier
    return money_amount(commission) + slippage * multiplier
