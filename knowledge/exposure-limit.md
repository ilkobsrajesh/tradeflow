# Risk check and exposure limit
Version: 1

## The limit
Every client has an exposure limit of 1,000,000. Exposure is the total value of the client's recent orders in a rolling window of 60 minutes, plus the value of the new order.

## Rejection for exposure
An order that would take exposure above the limit is rejected with the reason "exposure limit exceeded", followed by the exposure and the limit. The whole order is rejected, not only the part above the limit.

## What to do after a rejection
Place a smaller order, or wait for earlier orders to leave the 60-minute window. A rejected order is not retried automatically.

## Limit changes
Clients can ask client service for a limit review. A review takes up to 10 business days and approval is not guaranteed.
