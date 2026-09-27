# AGENTS.md

## Project

This repository contains the implementation of the graduation thesis:

**Vietnamese title:**  
Đánh giá và cải thiện độ bền vững của các mô hình phát hiện harmful language tiếng Việt trước các hiện tượng ngôn ngữ không chuẩn trên mạng xã hội.

**English title:**  
Robustness Evaluation of Vietnamese Harmful Language Detection Models under Non-standard Social Media Variations.

The dataset is ViHSD.

Task labels:

- CLEAN
- OFFENSIVE
- HATE

Main baseline models:

- PhoBERT
- ViSoBERT
- XLM-R

Before making significant implementation decisions, read:

- `docs/project_structure.md`
- `docs/master_pipeline.md`
- relevant files under `docs/rules/`

Do not silently change the research methodology.

---

## Research Scope

The project evaluates model robustness when the surface form of Vietnamese social-media text changes while meaning and ground-truth label are intended to remain unchanged.

The 7 controlled non-standard phenomena are:

1. Teencode / Social Spelling
2. Abbreviation
3. Keyboard / Input Error
4. Elongation
5. Missing Diacritics
6. Obfuscation
7. Spacing Manipulation

The current scope focuses on surface-form variations.

Do not introduce new phenomena into benchmark generation without an explicit methodology decision.

---

## Core Terminology

### Original Test

The official ViHSD test set.

Used for C1 and C2.

### Technical Preprocessing

Only fixes technical artifacts.

Current allowed operations:

- Unicode NFC normalization
- remove zero-width/invisible characters
- newline to space
- tab to space
- trim leading/trailing whitespace

Do NOT automatically:

- lowercase all text
- remove emoji
- remove punctuation
- normalize teencode
- normalize abbreviations
- remove/add Vietnamese diacritics
- collapse unusual internal spacing

because these operations may alter the phenomena being studied.

### Canonical Draft

A preliminary normalized form that may be generated with rule/AI assistance.

It is NOT ground truth.

### Canonical Reference

A human-reviewed reference sentence used to generate controlled perturbations.

It must preserve:

- meaning
- CLEAN/OFFENSIVE/HATE label
- relevant harmful-language cues

### Automatic Normalizer

The normalization system evaluated in C2/C4.

Canonicalization and automatic normalization are different concepts.

---

## Experiment Definitions

### C1 — Baseline

Original ViHSD Test
→ baseline classifier
→ Macro-F1 + Per-class F1

Models:

- PhoBERT
- ViSoBERT
- XLM-R

After C1, baseline checkpoints are frozen.

---

### C2 — Normalization Effect

Original ViHSD Test
→ automatic normalizer
→ SAME C1 classifier
→ Macro-F1 + Per-class F1

Do NOT normalize the training set for C2.

Do NOT retrain the classifier for C2.

---

### C3 — Robustness Evaluation

Controlled benchmark:

Canonical Reference
vs.
Perturbed Variants
→ SAME C1 classifier

Compare model performance on the same source population.

Primary outputs include:

- canonical Macro-F1
- perturbed Source-Balanced Macro-F1
- Robustness Drop
- Per-class F1
- Prediction Flip Rate

---

### C4 — Normalization Recovery

Perturbed Variant
→ Normalizer
→ SAME C1 classifier

Measure how much performance is recovered after normalization.

Potential metrics:

- Recovery Gain
- Recovery Rate

---

### C5 — Perturbation-aware Augmentation

Original TRAIN
+
Perturbed TRAIN generated from TRAIN ONLY
→ fine-tune new augmented model

Never train on perturbed test data.

Evaluate both baseline and augmented models on:

- Original Test
- controlled perturbation benchmark
- severity benchmark

---

### C6 — Unseen Variant Generalization

Split transformation mappings into:

- seen variants
- held-out unseen variants

The augmented model may only train on seen variants.

Evaluate on unseen variants to distinguish generalization from memorization.

---

## Controlled Benchmark Pipeline

The intended benchmark pipeline is:

Original ViHSD Test
→ Technical Preprocessing
→ Canonical Draft
→ Operational Rules
→ Eligibility Detection
→ Phenomenon × Label Audit
→ Stratified Source Sampling
→ Human Canonicalization
→ Human Validation
→ Final Canonical References
→ Controlled Perturbation Generation
→ C3 / C4 Evaluation

Do not directly perturb noisy raw ViHSD sentences for official robustness evaluation.

---

## Eligibility

Eligibility determines:

- whether a source can be used for a phenomenon
- which positions are valid perturbation targets

Eligibility and perturbation generation are different modules.

Expected separation:

`src/eligibility/`
determines **where** a phenomenon can be applied.

`src/perturbations/`
determines **how** the transformation is generated.

Avoid subjective/manual filtering when deterministic rules can be implemented.

Ambiguous cases should be marked for human review.

Suggested statuses:

- eligible
- not_eligible
- uncertain

---

## Part 1 — Single-position Robustness

Goal:

Measure the effect of perturbation TYPE.

Requirements:

- source must have at least one eligible position
- select exactly one eligible position
- generate all valid variants at that position
- keep ground-truth label unchanged
- preserve meaning

Different sources may generate different numbers of variants.

Therefore the primary perturbation metric uses source-balanced weighting.

For source i with n_i variants:

weight of each variant = 1 / n_i

Total weight per source = 1.

---

## Part 2 — Severity

Goal:

Measure the effect of perturbation INTENSITY.

Let:

- E = number of eligible positions
- k = number of positions actually perturbed

Severity:

severity = k / E

Target levels:

- Low ≈ 25%
- Medium ≈ 50%
- High = 100%

Always store the actual severity.

Prefer nested position selection:

Low positions
⊂ Medium positions
⊂ High positions

Avoid exhaustive Cartesian combinations.

---

## Sampling

Do not hard-code 300 sources per phenomenon before running the eligibility audit.

Process:

Eligibility Detection
→ counts by phenomenon and label
→ determine feasible benchmark size
→ stratified random sampling

Prefer balanced CLEAN / OFFENSIVE / HATE subsets for the controlled robustness benchmark if enough eligible examples exist.

The official C1/C2 evaluation keeps the original ViHSD test distribution.

Within a phenomenon:

- source IDs should be unique.

Across phenomena:

- source overlap is allowed.

---

## Repository Rules

Follow the structure documented in:

`docs/project_structure.md`

General responsibilities:

### `configs/`

Configuration and mappings.

### `data/`

Dataset artifacts and benchmark data.

### `notebooks/`

Colab/Jupyter experiments and exploratory execution.

### `src/`

Reusable implementation.

### `scripts/`

Executable pipeline entry points.

### `results/`

Experiment outputs.

### `docs/`

Research methodology and project documentation.

### `tests/`

Automated tests.

Do not place reusable project logic only inside notebooks.

When notebook code becomes reused across experiments, refactor it into `src/`.

---

## Data Lineage

Whenever possible, preserve:

source_id

The desired lineage is:

Original source
→ Preprocessed source
→ Canonical Reference
→ Perturbed Variant
→ Prediction
→ Metric

Experiment results should be traceable back to original ViHSD sources.

---

## Git Workflow

Stable branch:

`main`

Working branches:

- `Giang`
- `Tin`

Do not make experimental changes directly on `main`.

Workflow:

working branch
→ commit
→ push
→ Pull Request
→ review
→ merge into main

Do not rewrite shared branch history unless explicitly requested.

---

## Current Responsibilities

### Giang

Primary responsibilities currently include:

- project structure
- methodology documentation
- operational rules
- eligibility
- perturbation generation
- benchmark construction
- sampling
- evaluation utilities

### Tin

Primary responsibilities currently include:

- C1 baseline
- C2 normalization
- PhoBERT / ViSoBERT / XLM-R training and inference
- automatic normalizer integration
- model experiment outputs

This allocation may change later.

---

## Implementation Principles

1. Do not invent research methodology when requirements are unclear.
2. Ask or flag ambiguity instead of silently making a scientific decision.
3. Preserve reproducibility.
4. Prefer deterministic transformations when possible.
5. Keep transformation mappings/configuration separate from transformation logic.
6. Preserve source IDs throughout the pipeline.
7. Use fixed random seeds for sampling/experiments when applicable.
8. Do not introduce train/test leakage.
9. Do not modify raw data in place.
10. Do not overwrite intermediate datasets when versioned outputs are more appropriate.
11. Prefer small reusable functions over large notebook-only implementations.
12. Add tests for deterministic preprocessing and perturbation logic.

---

## Before Coding a New Research Component

Before implementing a new component:

1. Read the relevant methodology documentation.
2. Identify its expected input schema.
3. Identify its expected output schema.
4. Identify any unresolved methodology decision.
5. Do not code through unresolved scientific ambiguity.
6. Explain the proposed implementation before making large structural changes.

---

## Current Priority

The immediate pipeline priority is:

Operational Rules
→ Eligibility Detection
→ Eligibility Audit
→ Sampling
→ Final Canonical Reference
→ Part 1 Benchmark
→ Severity Benchmark
→ C3
→ C4

C1 and C2 are already being handled separately.

The primary objective is to freeze a defensible controlled benchmark before proceeding deeply into C5/C6.