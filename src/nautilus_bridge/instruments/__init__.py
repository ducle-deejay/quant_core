"""Instrument definitions and provider helpers for Nautilus Bridge."""

from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import PerpetualContract


SupportedInstrument = CryptoPerpetual | PerpetualContract
