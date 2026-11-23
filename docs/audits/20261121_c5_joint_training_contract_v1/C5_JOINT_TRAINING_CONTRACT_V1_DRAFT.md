# C5 Joint Training Contract V1 · DRAFT

**`C5_JOINT_TRAINING_CONTRACT_DESIGN_QA_PASS`**  
**`C5_TRAINING_CONTRACT_OWNER_ACCEPTANCE_PENDING`**

Phạm vi là chốt bằng chứng và đề xuất contract cho Giang, Tín review. Nguồn nghiên cứu được đối chiếu đến 21/11/2026. Hai frozen handoff và các manifest hiện có tiếp tục là thẩm quyền dữ liệu. Bản draft này gom các quyết định huấn luyện chung vào một chỗ. [YAML draft](../../../configs/models/c5_joint_training_contract_v1_draft.yaml)

## Thiết kế sáu runs

| Model ID | C5_A | C5_B |
|---|---|---|
| `phobert` | `C5_A/phobert` | `C5_B/phobert` |
| `visobert` | `C5_A/visobert` | `C5_B/visobert` |
| `xlm_roberta` | `C5_A/xlm_roberta` | `C5_B/xlm_roberta` |

Mỗi cặp dùng cùng pretrained repo, revision và hash assets. Khởi tạo mới từ pretrained đã pin, gọi `set_seed(42)` trước khi tạo model và tạo head ba nhãn theo C1. Training seed và data seed đều là **42**. Resume chỉ nạp checkpoint của chính run. Giữ model-native config với dropout và loss chuẩn từ authority. Cấu hình tương ứng cho hai nhánh dùng một profile duy nhất và lấy đúng hyperparameter mà C1 V2 đã chọn. [Bảng per-model](C5_PER_MODEL_HYPERPARAMETERS_V1.csv)

## C1 V2 thực thi và kế hoạch budget

Notebook `C1_FULL_OPTUNA_4_TRIALS_MYDRIVE_FINAL.ipynb` có **22** cell `%%writefile` tái tạo đúng **51.553 bytes** của script `8f67b02526681c9b3e7d901d2aa597b361887812f99004e255de43d760c6e8e0` trong run `C1_OPTUNA_V2_20261115_234902_a582dece`. Đã đối chiếu `TrainingArguments`, selected parameters, tokenizer/pretrained manifests và epoch logs. Selected Optuna trial là lịch sử C1. C5 có **0** trial và dùng quy tắc của **final C1 runs**.

| Model | Repo và revision | Tokenizer | LR | Epoch | Microbatch × accum | C1 best epoch / step | C5 steps mỗi run |
|---|---|---|---:|---:|---:|---:|---:|
| PhoBERT | `vinai/phobert-base-v2` · `86cd7fd4c148980922ac11a2cf5e257f2ba639e1` | `PhobertTokenizer`, BPE | `1.2853916978930139e-05` | 8 | 8 × 4 = 32 | 8 / 6.016 | 7.520 |
| ViSoBERT | `uitnlp/visobert` · `196a62afad9cbe4f52a54aabad828b13f0eec59a` | `XLMRobertaTokenizer`, BPE | `1.827226177606625e-05` | 4 | 8 × 2 = 16 | 3 / 4.509 | 7.516 |
| XLM-R | `xlm-roberta-base` · `e73636d4f797dec63c3081bb6ed5c7b0bb3f2089` | `XLMRobertaTokenizer`, Unigram | `1.827226177606625e-05` | 4 | 8 × 2 = 16 | 4 / 6.012 | 7.516 |

Chung cho cả sáu run là eval batch **16**, AdamW `adamw_torch`, betas **0.9 / 0.999**, epsilon **1e-8**, weight decay **0.01**, linear schedule, **200** warmup steps, gradient clip **1.0**, `gradient_checkpointing=false`, `dataloader_drop_last=false`, workers **0**. Dùng một GPU, FP16 AMP, BF16/TF32 tắt, `half_precision_backend=auto` theo C1. Giữ cuDNN deterministic=true, benchmark=false và `full_determinism=false` theo evidence. Kiểm tra scaler và phần batch cuối trong smoke.

Ngân sách dự kiến dùng `max_steps=-1` và giữ epoch C1. **30.060** dòng tạo **3.758** microbatch mỗi epoch. Trainer 4.53.3 tính ceiling qua accumulation, cho **940** updates/epoch với PhoBERT và **1.879** với hai model kia. Tương ứng **240.480** và **120.240** lượt đọc row mỗi run. Budget đồng nhất **bên trong mỗi cặp**. Actual global step, skipped AMP updates nếu có, và scheduler trace cần được kiểm tra trong triển khai sau. [Transformers 4.53.3](https://github.com/huggingface/transformers/blob/v4.53.3/src/transformers/trainer.py#L4870-L4897)

## Dữ liệu và preprocessing

Kế hoạch mỗi chiến lược gồm **24.048** Original TRAIN + **6.012** frozen augmented TRAIN = **30.060** dòng, với nhãn **24.858 / 2.007 / 3.195** theo CLEAN / OFFENSIVE / HATE. Original giữ đúng record order, duplicate, nhãn và chuỗi rỗng theo C1. Augmented dùng `perturbed_text` và `gold_label_id` trực tiếp từ frozen payload. Giữ `source_id`, `recipe_id`, `augmented_row_id`, row index và source hash để audit.

Dùng tokenizer slow riêng của từng model với `use_fast=False`, truncation bên phải, `max_length=128`, `padding=False` tại tokenize và dynamic right padding bằng `DataCollatorWithPadding`. Dùng input text trực tiếp, không chạy normalizer, word segmentation hay Unicode rewrite trên model-facing texts. Dữ liệu augmentation giữ trạng thái `ASSUMED_LABEL_PRESERVATION` và `UNVERIFIED`. [Original TRAIN audit](C5_ORIGINAL_TRAIN_IDENTITY_AUDIT.md) · [Frozen input audit](C5_FROZEN_DATASET_INPUT_AUDIT.md)

Đề xuất thứ tự future Combined TRAIN là Original C1 records trước, rồi augmentation xếp theo `original_train_row_index` và `allocation_ordinal` trong từng source. Cách này khớp source tại mỗi training slot giữa hai nhánh, giữ nguyên lineage và frozen files. Đã so khớp **6.012** slot từ metadata. Thứ tự này cần Owner chốt trước preparation.

## Original DEV và checkpoint

Evaluation và save theo **epoch** trên cùng **2.672** Original DEV rows. `eval_macro_f1` tính trên labels `[0,1,2]`, dự đoán bằng `argmax`, `zero_division=0`. Chọn điểm cao nhất, hòa thì giữ epoch đầu đạt điểm đó theo phép so `>` của Trainer. Giữ `load_best_model_at_end=true`; re-evaluate selected weights trên Original DEV và tách log hậu kiểm khỏi danh sách epoch ứng viên. Không early stopping. Original TEST và C3 robustness TEST không tham gia training, cấu hình, chọn checkpoint hay quyết định resume. [Transformers 4.53.3](https://github.com/huggingface/transformers/blob/v4.53.3/src/transformers/trainer.py#L2876-L2908)

## Khác biệt với C1 và giới hạn

C5 dùng **6.012** augmented records thêm vào TRAIN, nên số update và chiều dài linear schedule tăng dù giữ nguyên epoch và LR. Tắt Optuna, giữ hyperparameter đã chọn. Runtime dự kiến tham chiếu stack C1, nhưng C5 lock và notebook SHA chờ bước riêng. C5-A/C5-B cùng **3.010** source IDs và usage nhưng khác phân bố k tại **316** source và **58/63** joint cells. Vì vậy diễn giải cặp A/B là đối chiếu hai allocation strategies được ghép theo source, với marginal label/k và budget chung. [Fairness QA](C5_JOINT_TRAINING_FAIRNESS_QA.md) · [Owner review](C5_CONTRACT_OWNER_REVIEW.md)
