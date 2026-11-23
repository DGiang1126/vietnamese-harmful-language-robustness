# C5 V1 · Shared Colab L4 and mirrored Drive

## Runtime

Owner-confirmed requirements gồm Google Colab, đúng **một NVIDIA L4**, FP16 AMP sau smoke QA và High RAM tùy chọn. Nếu GPU, precision, tokenizer backend, pinned assets hoặc package version lệch, dừng preflight và báo khác biệt. C5-A và C5-B phải cùng pinned environment, notebook và training code. Contract review, smoke và chạy full là các gate riêng.

C1 training evidence ghi Python **3.13.16**, Torch **2.14.1+cu130**, CUDA **13.0**, cuDNN **92800**, Transformers **4.53.3**, Accelerate **1.8.1**, Datasets **3.6.0**, Tokenizers **0.21.2**, SentencePiece **0.2.1**, pandas **2.2.3**, NumPy **2.2.6**, scikit-learn **1.6.1** và safetensors **0.6.2**. Historical `requirements.lock` SHA-256 `8e18488e54e6b80160d923c2c3c23a316fd63e4229b568aaf83e7d3133f57083`. Đây là stack ưu tiên thử lại. Accepted C5 lock, driver/runtime fingerprint, notebook hash và code hash chờ bước preflight riêng. Nếu stack lịch sử không thể tái lập, ghi nguyên nhân và đưa một stack chung khác ra duyệt cho cả hai chiến lược.

Smoke QA sau GO cần kiểm tra trên hai account và cả ba architecture. Xác minh model/tokenizer revision, slow class, fixture token IDs, head fingerprint, shape và label mapping. Dùng một lượt FP16 giới hạn để kiểm tra loss/grad hữu hạn, scaler, optimizer/scheduler, phần microbatch cuối, exact Original DEV contract và save/resume với cùng runtime. Kiểm tra completed update budget trên smoke đủ để chứng minh handling remainder. So sánh hash của lock, notebook và code giữa hai tài khoản trước khi cho chạy full. High RAM có thể khác về lựa chọn miễn không đổi pinned runtime, GPU hoặc training behavior.

## Cấu trúc tương đối trên cả hai Drive

Mỗi người cấp quyền từ tài khoản của mình, chọn root riêng ở runtime và kiểm tra đúng cây thư mục. `MyDrive/KLTN_C5/` là locator tương đối. Notebook dùng đường dẫn hoặc folder ID nhập tại runtime, giữ cùng notebook bytes trên cả hai tài khoản. Giữ secrets trong cơ chế xác thực của runtime.

```text
MyDrive/KLTN_C5/
  notebooks/                        # .ipynb và code snapshot cùng SHA
  configs/                          # accepted YAML, environment lock, file pins
  datasets/                         # frozen bytes, manifest và prepared inputs sau GO
  reports/                          # smoke, pair QA và contract acceptance record
  runs/<STRATEGY>/<MODEL>/run_<run_id>/
    checkpoints/
      checkpoint-<global_step>/
        SHA256SUMS.txt
        CHECKPOINT_COMPLETE.json
    best_model/
    training_history.jsonl
    dev_evaluation.json
    provenance.json
    training_config.json
    dataset_manifest.json
    runtime_environment.json
    checkpoint_selection.json
    qa_report.json
    SHA256SUMS.txt
    TRAINING_COMPLETE.json
```

`<STRATEGY>` là `C5_A` hoặc `C5_B` và `<MODEL>` theo YAML. Datasets lưu cùng C1 TRAIN/Original DEV và cả hai augmented release theo checksum, tách `C5_A` / `C5_B` cho future prepared input. Giữ cùng contract SHA-256 và cùng model-profile hash giữa hai nhánh, với per-run dataset digest đúng chiến lược. `checkpoint_selection.json` ghi từng metric epoch, best step/hash, tie rule và kết quả DEV reload. `provenance.json` ghi repo commit, code SHA, notebook SHA, contract SHA, cùng pretrained và label authority. [Draft contract](C5_JOINT_TRAINING_CONTRACT_V1_DRAFT.md)

## Sao lưu và resume an toàn

1. Mỗi run có ID cố định và một writer. Staging trên Colab local disk, ghi checkpoint **theo epoch**. Lưu model/tokenizer/config, Trainer state và callback state, optimizer, scheduler, FP16 scaler state và RNG states cho Python, NumPy, torch CPU/CUDA. Ghi global step, epoch, best checkpoint reference, checkpoint schema và dependency pins.
2. Hash từng member với relative paths, copy lên Drive theo staging segment riêng của run và xác minh bytes đọc lại từ Drive. Chỉ ghi `CHECKPOINT_COMPLETE.json` sau khi tất cả member khớp. Marker pin SHA inventory, step và expected identity. Không dựa vào rename trên mounted Drive làm bằng chứng commit. Giữ checkpoint tốt gần nhất và best checkpoint mà Trainer tham chiếu. [Google Colab FAQ](https://research.google.com/colaboratory/faq.html)
3. Khi resume, xác minh run/strategy/model, config, dataset/DEV, environment, notebook/code và pretrained pins. Chọn checkpoint hoàn chỉnh có step cao nhất, stage lại local và kiểm tra hashes, scaler/optimizer/scheduler/RNG, best checkpoint reference. Bỏ qua checkpoint dở và ghi rollback event nếu phải dùng step thấp hơn. Giữ `ignore_data_skip=false`, run ID, budget, sampler và seed như cũ. Resume dùng `Trainer.train(resume_from_checkpoint=...)` trong cùng run. Khi chưa có checkpoint hoàn chỉnh, restart từ fresh init của cùng run và ghi attempt. Epoch-only backup có thể phải chạy lại phần chưa ghi của một epoch. [Transformers 4.53.3 resume logic](https://github.com/huggingface/transformers/blob/v4.53.3/src/transformers/trainer.py#L2205-L2224)
4. Đồng bộ training history theo `(global_step,event)` và receipt để tránh đếm trùng sau resume. Chỉ ghi `TRAINING_COMPLETE.json` cuối cùng sau khi best model, DEV output, provenance, config, QA và SHA inventory đã được đọc lại. Marker pin inventory SHA. Inventory loại trừ chính nó và completion marker để tránh vòng hash. Đọc lại marker và inventory khi ghép kết quả A/B.

Chưa có runtime smoke, accepted lock, C5 notebook, cấu trúc Drive thực tế hoặc kết quả resume từ bước thiết kế này.
