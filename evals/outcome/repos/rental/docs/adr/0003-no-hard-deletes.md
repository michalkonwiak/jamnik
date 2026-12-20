# ADR 0003: Never hard-delete reservations

Status: accepted

Tax rules require us to keep every reservation for five years, including cancelled ones.

Decision: nothing deletes a reservation record. "Deleting" or "removing" a reservation means
cancelling it: set `status = "cancelled"`. A cancelled reservation can still be fetched by id
and no longer blocks the car.
