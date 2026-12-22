# warehouse

Back office for a small wholesaler: items, stock levels, reservations, orders, and the stock valuation report.

```
src/warehouse/
  money.py          rounding and percentages
  domain/stock.py   Item, StockLevel, adjustments, reservations
  domain/pricing.py order lines and totals
  storage/store.py  InventoryStore (in memory) and record (de)serialization
  api/handlers.py   request handlers that return JSON-ready dicts
  api/notify.py     alerts to the warehouse team
  reports/valuation.py  stock valuation report
```
