# OBF35 v3 candidate integration

Ngày 2026-10-24. Lexical consensus35 được tích hợp trong resource riêng
`configs/perturbations/obfuscation_targets_v3_candidate.yaml` (`v3/candidate`),
không thay historical `obfuscation_targets_v2.yaml` hoặc A2 frozen artifacts.
File v2 hiện tại vẫn có lifecycle `v2/provisional`; không relabel file lịch sử.

Authority tại `data/manifests/g2/obf35_candidate_authority_v3.json` giữ proposal IDs,
canonical targets, cả hai lexical reasons,105 subtype first-pass decisions/reasons,
17 observed records, evidence refs, restrictions và18 historical AI-change records.
Source hashes/locators là lineage, không phải workbook/Downloads runtime dependency.
Loader kiểm tra SHA trước JSON parse, duplicate keys, confined path, lifecycle,
semantic scope seal và exact operator/helper/config/rule file hashes. Không repin
`mapping_detector.py` hoặc suy từ byte hashes ra Human approval/signoff.

Candidate layer riêng `src/eligibility/obf35_candidate.py` dùng full-boundary SEP,
frozen v1 single whole-grapheme LEET và explicit `m9e_refined` MASK. Operators,
historical/default MASK và OBF18 detector không sửa. Pipeline opt-in:

```powershell
python -B -X utf8 scripts/05_run_eligibility.py --input <small-input.csv> --output <candidate.csv> --counts-output <counts.csv> --detectors obfuscation --obfuscation-mode v3_candidate --obfuscation-mask-policy m9e_refined
```

`--obfuscation-candidate-config` cho phép chỉ định explicit candidate YAML; không
dùng `--configs` TC/ABB. V3 không được ngầm override default historical MASK;
thiếu explicit refined policy thì fail trước output. Nhánh v1/v2/default giữ nguyên.
Receipt `.obf35_receipt.json` bind resource/authority/operator/CLI/module/input/output
hashes và release/contextual flags false. Counts là matched positions/records,
không là eligible population. Receipt của TC/ABB/EL giữ contract; shared CLI code
hash thay đổi phản ánh implementation mới, không chứng nhận historical frozen run.

Guard theo từng variant giữ target/form trace, không loại toàn canonical target:

- `h*n`, `đ4m`, `đ*m`, `đ*p` được HOLD bằng NFC/casefold comparison.
- NOT_SUITABLE: subtype bị disabled; runtime không gọi operator cho subtype đó.
- NOT_APPLICABLE_IN_V3_SCOPE: không gọi operator, không sinh variant.
- UNCERTAIN: HOLD, không promote thành APPROVE.
- SUITABLE_WITH_RESTRICTIONS: chỉ structural checks chưa thực thi được các điều
  kiện sense/recoverability/meaning trong nguyên văn reasons; hiện chưa có safe
  occurrence clearance, nên HOLD các variants có điều kiện đó. Không tự dựng POS,
  semantic model, lexical whitelist hoặc Human clearance để vượt guard.

Inventory và mechanically permissible alternatives vẫn được giữ. Một alternative
không collision có thể còn HOLD vì restriction độc lập; việc đó không phải blanket
target exclusion do collision. Không đặt quota ACTIVE. Current first-pass inputs
không có unrestricted/executable context clearance nên có thể chưa có usable
alternatives dù lexical scope load/matching và structural operator checks PASS.

Giữ common16-column schema. Held match records có `candidate_variants=[]`, count0,
`eligibility_status=candidate`; `review_note` lưu proposal ID, original first-pass,
nguyên văn reason, variant-specific gates và full resource provenance. Không dùng
HOLD inventories làm generated benchmark variants. `candidate_output_sentences`
chỉ chứa ACTIVE alternatives. Output offsets là half-open NFC Python codepoints;
raw NFD có SHA riêng, không được splice bằng NFC offsets mà coi là original offsets.

Observed CH!CH/n*ng/bi.ến không được dùng để manufacture approved generated forms.
Giữ18 AI recommendations riêng, không tuyên bố Tín đã xác nhận hoặc giải quyết chúng.
PIN_BLOCKED/provenance limitations của audit vẫn nguyên vẹn; dedicated candidate
dependency pins không thay thế full historical execution/release closure.

Candidate integration hoạt động không đồng nghĩa technical certification DONE,
Human contextual eligibility, Stage J hoặc official resource release. Không có
authorization benchmark/model execution. Frozen Operational Rules không đổi.
