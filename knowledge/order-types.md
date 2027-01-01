# Orders and symbols
Version: 1

## Required fields
An order needs a symbol, a side (buy or sell), a whole-number quantity above zero and a price above zero. An order with a missing or invalid field is refused at entry and never receives an order ID.

## Tradable symbols
Five fictional symbols can be traded: ACME, GLOBX, NOVA, ORBIT and ZEN.

## Order price and execution price
The price on the order is a reference used for the risk check. It is not a guaranteed limit. The order executes at the current market price adjusted by the spread, so the execution price can differ from the order price.

## No partial fills
An order is filled completely or rejected. There are no partial fills.
