# ADR 0002: Round money half up, per line

Status: accepted

Every percentage applied to money is rounded to a whole grosz, half up, once per order line, with `warehouse.money.percent_of`. Totals sum rounded lines.
