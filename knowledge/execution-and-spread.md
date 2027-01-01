# Execution and spread
Version: 1

## Spread
A buy order executes at the market price plus 0.05%. A sell order executes at the market price minus 0.05%. The spread is part of the execution price and is separate from commission.

## Stale or missing prices
If there is no market price for a symbol, or the latest price is too old, matching rejects the order instead of executing it at an unreliable price. The rejection reason names the symbol. The client can place the order again once prices are updating.

## Rounding
Execution prices are rounded to four decimal places.
