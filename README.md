# Codex Config Drift Audit

Original offline skill for comparing a declared expected normalized JSON configuration against a candidate. It reports nested missing/unexpected keys and indices, scalar changes, type drift, reviewed intentional overrides and unused overrides without exposing scalar values.

## Install and invoke

Copy the full `.agents/skills/config-drift-audit/` directory into the target project's `.agents/skills/`, preserving `scripts/` and `references/`. In Codex, use `$config-drift-audit` with the supplied files, e.g. “Audit expected.json versus candidate.json; expected.json is authoritative, only the listed scalar overrides are approved.” See [OpenAI Agent Skills](https://developers.openai.com/codex/skills).

From this package, run with Python 3 (standard library only):

```sh
python3 .agents/skills/config-drift-audit/scripts/audit.py examples/expected.json examples/candidate.json --expected-baseline --overrides examples/overrides.json
python3 -m unittest discover -s tests -v
```

See [format and policy](.agents/skills/config-drift-audit/references/format.md). Sample data is synthetic. Exit 0 = no unallowed drift; 1 = unallowed drift; 2 = invalid input; 3 = baseline not declared. Exit zero is not a safety or readiness certification. No files are changed, no service is contacted, and no secrets are fetched. Key labels/paths are observable; normalize sensitive key names before use. The tool is not a secrets scanner.
