# ADR 0001: The domain is pure

Status: accepted

`warehouse.domain` holds the business rules. It does not import the API, storage, or reports, and it does no I/O. Side effects (alerts, persistence) belong to `warehouse.api`, which acts on what the domain returns.
