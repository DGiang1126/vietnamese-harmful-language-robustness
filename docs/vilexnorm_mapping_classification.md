# ViLexNorm mapping pre-classification

Input:

\`data/interim/vilexnorm_raw_mapping_candidates.csv\`

Run:

\`\`\`bash
python scripts/04_classify_vilexnorm_mappings.py
\`\`\`

Output:

\`data/interim/vilexnorm_mapping_classified.csv\`

Important:

- \`proposed_phenomenon\` is an automatic proposal only.
- \`review_status\` remains \`unreviewed\`.
- Teencode and ambiguous abbreviation candidates still require human review.
- The classifier follows the frozen Operational Rules v1 boundaries where a
  deterministic rule exists; otherwise it intentionally prefers
  \`Teencode Candidate\` / \`Needs Review\` instead of auto-approving mappings.
