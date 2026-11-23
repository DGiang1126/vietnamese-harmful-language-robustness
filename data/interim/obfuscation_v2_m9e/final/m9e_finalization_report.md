# M9E finalization — Human-Validated Obfuscation v2 decisions

Final decisions originate only from **CONSENSUS** or **JOINT_ADJUDICATION**. Rule-excluded historical rows have no final benchmark decision.

## Partition and final decisions

| Level | Rule excluded | Consensus | Joint adjudication | Total | Eligible | Uncertain | Rejected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LEXICAL | 16 | 79 | 29 | 124 | 79 | 24 | 5 |
| CONTEXTUAL | 45 | 251 | 34 | 330 | 271 | 14 | 0 |

Eligible contextual occurrences: **271**. This set is filtered by contextual scope and contextual final decision only; lexical decisions are retained separately.

## Subtype distribution

| Level | Subtype | Total | Eligible | Uncertain | Rejected | Rule excluded |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| LEXICAL | OBF_SEP | 48 | 48 | 0 | 0 | 0 |
| LEXICAL | OBF_SUB_LEET | 28 | 15 | 9 | 4 | 0 |
| LEXICAL | OBF_MASK | 48 | 16 | 15 | 1 | 16 |
| CONTEXTUAL | OBF_SEP | 126 | 126 | 0 | 0 | 0 |
| CONTEXTUAL | OBF_SUB_LEET | 66 | 62 | 4 | 0 | 0 |
| CONTEXTUAL | OBF_MASK | 138 | 83 | 10 | 0 | 45 |

## Technical QA and lineage

- All template keys occur exactly once across the three scope partitions.
- No refined-rule MASK exclusion leaks into the eligible set.
- Original reviewer decisions and reasons are preserved unchanged.
- All adjudication fields were complete and final decisions were in the allowed enum.
- All contextual generated sentences reconstruct from Final Canonical and offsets.
- Inputs and SHA-256 hashes are recorded in metadata.

## Output files and SHA-256

- `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness\data\interim\obfuscation_v2_m9e\final\m9e_final_lexical_decisions.csv` — `d00d1bc8cdd05026513d23a91650a9a549288e43c6f0e917e0af4227e425c19c`
- `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness\data\interim\obfuscation_v2_m9e\final\m9e_final_contextual_decisions.csv` — `3ef6057cb80a6b85ec4c9d6a0dea35c29e5f2c673cb721279d529824c5ceb8a3`
- `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness\data\interim\obfuscation_v2_m9e\final\m9e_final_eligible_contextual.csv` — `00f8236d709571e9a4ac95bfc5e44cc721e941cc25ee30ac00bef4f3de452aab`
- `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness\data\interim\obfuscation_v2_m9e\final\m9e_finalization_metadata.json` — `65ff40bf6767060a04cd37ccaff3c8014b76773386bad5b8f59fb37fbba596d6`
- `D:\HK1_IUH_22646851_Final\KLTN\vietnamese-harmful-language-robustness\data\interim\obfuscation_v2_m9e\final\m9e_finalization_report.md`

No classifier, normalizer, Severity, or C3 benchmark construction was run.
