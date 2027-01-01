# Settlement delays and failures
Version: 1

## Delayed settlement
Settlement is late when an order has been FILLED for more than 5 seconds without becoming SETTLED. The operations team is alerted automatically. The execution price does not change because of the delay.

## Compensation
If a settlement is delayed by more than one business day because of a TradeFlow fault, the settlement fee for that order is refunded.

## Checking a settlement
The client can ask the assistant for the status of an order by its order ID. The settled amount and time appear once the order is SETTLED.
