# ADR 0001: Reservations use dates, not times

Status: accepted

Reservations store a start date and an end date with no time of day. Branch opening hours make
times meaningless for pricing, and dates avoid time zone bugs.
