# Order lifecycle
Version: 1

## Statuses
NEW: the order was accepted for processing. RISK_APPROVED: it passed the risk check. FILLED: it was executed. SETTLED: cash and securities were exchanged. REJECTED: it was stopped by the risk check or by matching.

## Normal timing
Most orders go from NEW to SETTLED in under one second. An order that stays FILLED for more than a few seconds is waiting for settlement and needs no action from the client.

## Cancelling or changing an order
Orders cannot be cancelled or changed after entry, because they normally execute in under one second. To reverse a position, place an order on the opposite side.
