# Correction to the gate study record comparison

The original [gate study](FIELD-TIMING.md) saved a format identifier, a protocol digest and a calculation. The initial verification command compared the calculation alone to that entire record. It stopped with `changed first sweep` before the call to grade either follow-up. At that point the repaired files had been downloaded. Preliminary structural checks had read the event counts, table dimensions and first packet layout. The independent native audit was also underway. The existence and direction of the repair were already public.

The [corrected comparison](../tools/field_repair.py) reconstructs the **whole** original record and requires byte identity with [the saved choice](../output/field/timing/discovery.json). It calls the unchanged original decision function on both additional scans. Neither the test, the costs, the candidate set nor the study measurements changed. Keep the [original source](../tools/field_intervention.py) for its locked numerical functions. Its first verification entry point reproduces the comparison error.

Use the corrected replay from the checkout root.

~~~sh
python3 -m tools.field_repair --download --check
~~~

For local replay use `--from-dir`. Because both bundles have the same file names, keep the complete catalog paths in the local archive or prefix each file name with `timing-before-` or `timing-after-`. Do not unpack or run any software from the source bundles. Only the selected data members are read into memory.
