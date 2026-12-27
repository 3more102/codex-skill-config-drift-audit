---
name: config-drift-audit
description: Compare an explicitly declared expected normalized JSON configuration against a candidate for exact nested missing, unexpected, changed and type drift, including reviewed exact-path overrides. Use for local configuration review, not scanning, secret discovery or live infrastructure changes.
---

# Configuration drift audit

1. Identify the authoritative expected baseline and candidate supplied by the user. Do not assume an old snapshot is the desired configuration. Verify the same representation and normalization conventions; no file discovery is required.
2. Use the bundled [format and override rules](references/format.md). Keep secret values out of reports and do not include sensitive strings in key names or override paths. Avoid copying input values into chat. If key names themselves are sensitive, normalize them to stable non-sensitive identifiers first.
3. Audit with `python3 <skill-directory>/scripts/audit.py expected.json candidate.json --expected-baseline [--overrides overrides.json]`. Only declare `--expected-baseline` when the user specifies or evidence establishes the expected baseline. An allowed override must be explicitly reviewed and address just an existing same-type scalar change; it never masks missing, unexpected or type drift, child paths, or a whole subtree.
4. Report drift categories and paths, intentional overrides and unused overrides separately. Exit 0 means no unallowed differences under this policy; exit 1 means drift; exit 2 means invalid evidence; exit 3 means baseline not declared. Absence of drift is not proof the config is safe, operationally correct or authorized.
5. Keep inputs unchanged. Do not resolve secrets, apply config changes, contact services, or publish data unless separately requested and authorized.

Array elements compare by index, not identity; report normalization/ordering limitations when they matter. Exact matching does not infer intent or application-specific semantic equivalence.
