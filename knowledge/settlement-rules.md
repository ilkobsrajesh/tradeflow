# Settlement rules
Version: 1

## Settlement cycle
TradeFlow settles each order immediately after execution (T+0). There is no two-day waiting period.

## Settlement amount
The settlement amount is the executed quantity multiplied by the execution price, rounded to four decimal places. Commission and settlement fee are billed separately and are not included.

## One settlement per order
Each order settles exactly once. If a settlement message is repeated inside the system, the repeat is ignored and the client is never charged twice.
