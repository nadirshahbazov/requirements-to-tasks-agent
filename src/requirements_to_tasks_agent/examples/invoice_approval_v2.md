# Invoice approval 📋

- REQ-01: A finance clerk can submit an invoice.
- REQ-02: Submission must include a supplier ID, invoice number, and a strictly positive amount.
- REQ-03: The system must reject duplicate supplier ID and invoice number pairs.
- REQ-04: Managers must approve invoices above an explicit threshold of EUR 2,000.
- REQ-05: The requester must not approve their own invoice.
- REQ-06: The audit log must record actor, timestamp, and reason for each approval or rejection.
- REQ-07: Reports must be fast.
- REQ-08: Automatic payment execution is explicitly excluded.
- REQ-09: An auditor can export the audit log as CSV.
