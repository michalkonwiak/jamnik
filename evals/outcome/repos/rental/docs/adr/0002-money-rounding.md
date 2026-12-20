# ADR 0002: Round money half to even

Status: accepted

Our accounting system (Symfonia) rounds half to even. Quotes that round differently create
one-grosz differences that accounting has to correct by hand every month.

Decision: every percentage applied to money is rounded to a whole grosz using round half to even,
once per percentage. Use `rental.money.percent_of`.
