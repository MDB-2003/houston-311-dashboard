# Houston 311 data definitions

## Records and duplicate case numbers
A record is a row of the cleaned service-request export. Case Number identifies a case, but repeated case IDs are retained as separate observations because their workflow/history meaning has not been validated. Counts describe records, not unique residents or unique cases. The grouped snapshot does not contain case IDs and cannot calculate filtered unique-case counts.

## Resolution time and median
Resolution hours equal Closed Date minus Created Date Local, divided by 3,600 seconds. Missing or unparseable closure dates and negative intervals are excluded. Zero-duration records are valid. The exact median uses individual valid intervals, not histogram bins or an average of group medians. Its sample count is the number of valid intervals, not all selected records. Timestamps are naive local clock values: no timezone conversion, DST correction, or business-hour adjustment is applied.

## Missing closure dates, routed records, and SLA
A missing closure date is an empty Closed Date field, not proof that a request is unresolved, open, or overdue. Routed review candidates require status Routed, a missing closure date, and Resolve By Time earlier than Extract Date. This cohort is not a count of confirmed SLA violations. Workflow status, deadline meaning, and timestamp semantics require validation before making that claim.

## Creation period and observation window limitations
The dataset covers requests created from January 1 through December 31, 2025. Grouping month is based on Created Date Local, not closure month. Some closure timestamps extend into 2026, so completion comparisons depend on the observation window. This is a static CSV-derived snapshot, not a live city feed. Other creation years are rejected during aggregation.

## Scope, limitations, and available dimensions
The snapshot contains month, department, incident type, status, channel, record counts, missing closure counts, duration bins, and valid record-level duration hours. All requested supported filters are combined with AND. It cannot answer neighborhood/address analyses, causes, predictions, per-resident rates, or filtered unique-case counts. Department workload means number of records assigned to a department, not staffing, cost, or effort.
