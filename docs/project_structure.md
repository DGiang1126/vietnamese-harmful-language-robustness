# Project Structure

Tài liệu này mô tả cấu trúc chuẩn của repository **vietnamese-harmful-language-robustness** và quy ước làm việc của nhóm.

## Cấu trúc tổng thể

```text
vietnamese-harmful-language-robustness/
├── README.md
├── .gitignore
├── requirements.txt
├── configs/
│   ├── labels.yaml
│   ├── models/
│   └── perturbations/
├── data/
│   ├── raw/
│   ├── interim/
│   ├── processed/
│   └── manifests/
├── notebooks/
├── src/
│   ├── data/
│   ├── models/
│   ├── normalization/
│   ├── canonical/
│   ├── eligibility/
│   ├── perturbations/
│   ├── evaluation/
│   ├── augmentation/
│   └── analysis/
├── scripts/
├── results/
│   ├── c1/
│   ├── c2/
│   ├── c3/
│   ├── c4/
│   ├── c5/
│   ├── c6/
│   ├── tables/
│   └── figures/
├── docs/
│   ├── project_structure.md
│   ├── rules/
│   └── weekly/
└── tests/
```

## Ý nghĩa từng phần

### README.md
Trang giới thiệu chính của project: tên đề tài, mục tiêu, dataset, models, labels, experiments và cách chạy.

### .gitignore
Loại khỏi Git các file không nên push như raw data, checkpoint, cache, notebook checkpoint, .env và file tạm.

### requirements.txt
Danh sách dependency Python dùng chung cho local và Google Colab.

## configs/
Chứa cấu hình, mapping và tham số; không chứa logic chính.

OBF53 unified `obfuscation_targets.yaml` là v4/pre_release với origin-specific
operator policies, opt-in qua `src/eligibility/obf53_prerelease.py`. Authority ở
`data/manifests/g2/obf53_prerelease_authority_v4_r2.json`; compact YAML chỉ giữ
ordered canonical targets, còn original v4 authority giữ nguyên làm history.
Exact old YAML snapshots
ở `tests/fixtures/obf53_legacy_20261024/`. Legacy YAML vẫn giữ trong configs tới
khi có explicit release/cleanup approval. Xem `docs/rules/obf53_prerelease.md`.

- `labels.yaml`: ánh xạ CLEAN / OFFENSIVE / HATE.
- `models/`: cấu hình PhoBERT, ViSoBERT, XLM-R.
- `perturbations/`: mapping/rules cho 7 phenomena.

TC/ABB `v4/candidate` (TC32 + ABB135, chờ Giang acceptance) dùng YAML gọn trong `configs/perturbations/` cho operational
mappings và tham chiếu SHA-256 tới authority manifest chung bên dưới; metadata
identity/restriction chi tiết không lặp lại trong YAML.

## data/
Theo dõi data lineage.

- `raw/`: dữ liệu gốc ViHSD, không chỉnh sửa trực tiếp.
- `interim/`: dữ liệu trung gian như preprocessing, canonical draft, eligibility.
- `processed/`: benchmark/dataset đã hoàn thiện để chạy experiment.
- `manifests/`: source IDs, sampling seed, benchmark version và metadata tái lập.
- `manifests/g2/tc_abb_candidate_authority_v4.json`: working authority/provenance có version
  cho TC/ABB candidate; giữ identities, case decisions, occurrence HOLDs, exclusions
  theo phenomenon và contextual restrictions. Loader kiểm tra hash trước khi parse.
  Historical evidence locators là lineage, không là phụ thuộc runtime bên ngoài repo.
- `manifests/g2/tc_abb_candidate_authority_v3.json`: baseline TC32 + ABB100 bất biến;
  YAML byte-exact tại `tests/fixtures/tc_abb_ready35/baseline_v3/`, load độc lập qua closed registry.
  Chi tiết candidate và audit-only serializer: `docs/releases/G2_TC_ABB_READY35_CANDIDATE_V4.md`.
- `manifests/g2/obf35_candidate_authority_v3.json`: OBF35 lexical/first-pass/evidence
  authority và variant guards cho dedicated v3 candidate YAML; không thay OBF18
  historical resource hoặc cấp official release. Chi tiết ở `docs/rules/obf35_candidate_v3.md`.

## notebooks/
Notebook Colab/Jupyter để fine-tune, inference, demo và exploration. Logic dùng lại nhiều lần nên dần chuyển sang `src/`.

## src/
Source code tái sử dụng của project.

- `data/`: load dữ liệu, preprocessing, sampling, validation.
- `models/`: training, checkpoint loading, inference.
- `normalization/`: wrapper cho normalizer, dùng ở C2/C4.
- `canonical/`: canonical draft và validation.
- `eligibility/`: xác định câu/vị trí eligible cho từng phenomenon.
- `perturbations/`: sinh controlled perturbations.
- `evaluation/`: Macro-F1, per-class F1, source-balanced metrics, robustness, recovery, flip rate.
- `augmentation/`: build perturbed training data cho C5.
- `analysis/`: error analysis và case analysis.

## scripts/
Các entry point để chạy pipeline. `src/` chứa function/library; `scripts/` gọi các function đó để chạy một tác vụ hoàn chỉnh.

Ví dụ sau này:
- `03_preprocess_test.py`
- `05_run_eligibility.py`
- `06_build_part1.py`
- `07_build_severity.py`
- `08_run_c3.py`
- `09_run_c4.py`

## results/
Output của experiments.

- `c1/`: Baseline.
- `c2/`: Normalization Effect.
- `c3/`: Robustness.
- `c4/`: Normalization Recovery.
- `c5/`: Augmentation.
- `c6/`: Unseen Variant Generalization.
- `tables/`: bảng cho báo cáo.
- `figures/`: biểu đồ/hình.

Phân biệt:
- `data/` = dữ liệu/benchmark đầu vào.
- `results/` = kết quả sau khi chạy experiment.

## docs/
Tài liệu methodology và vận hành project.

- `project_structure.md`: file hiện tại.
- `rules/`: operational rules cho 7 phenomena.
- `weekly/`: nhật ký tiến độ tuần, issue, decisions và kế hoạch tiếp theo.

## tests/
Unit tests cho preprocessing, eligibility, perturbation generators và metrics.

## Quy ước tạo file
Không cần tạo hàng chục file .py trống. Chỉ tạo skeleton thư mục trước; module nào bắt đầu code thì mới tạo file. Các file `.gitkeep` chỉ giúp Git lưu thư mục rỗng và có thể xóa khi folder đã có file thật.

## Branch workflow

Repository dùng ba branch ở giai đoạn hiện tại:

```text
main
├── Giang
└── Tin
```

### main
Branch ổn định. Không code thử nghiệm trực tiếp trên main. Chỉ merge code đã review/chấp nhận.

### Giang
Branch làm việc của Giang, trước mắt cho:
- repo/docs;
- operational rules;
- eligibility;
- perturbations;
- benchmark generation;
- sampling/evaluation utilities.

### Tin
Branch làm việc của Tín, trước mắt cho:
- C1 baseline;
- C2 normalization;
- model training/inference;
- normalizer;
- experiment outputs liên quan.

## Workflow Git

```bash
git switch <branch>
git pull
# code...
git status
git add <files>
git commit -m "Mô tả thay đổi"
git push
```

Khi phần việc ổn:

```text
Giang/Tin
→ Pull Request
→ review
→ merge vào main
```

Khi main có thay đổi mới:

```bash
git switch main
git pull
git switch Giang   # hoặc Tin
git merge main
```

## Local và Colab

### Local
Phù hợp cho Git, preprocessing, operational rules, eligibility, perturbations, sampling, evaluation và analysis.

### Google Colab
Phù hợp cho fine-tuning và inference cần GPU. Colab vẫn clone cùng repo và checkout branch phù hợp.

## Nguyên tắc
- GitHub repo là source of truth cho code.
- Checkpoint lớn lưu ngoài Git, ví dụ Google Drive/Hugging Face.
- Không chỉnh sửa dữ liệu raw.
- Code reusable nên dần được tách từ notebook sang `src/`.
- main chỉ chứa phiên bản ổn định.
