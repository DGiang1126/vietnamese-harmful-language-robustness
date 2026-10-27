# OBF53 unified technical pre-release — 2026-10-24

Đặc tả OBF53 ngày 2026-10-24 cho phép tách structural validity, technical source
eligibility trước Stage H và contextual approval ở Stage J. Đây là thay đổi policy
được người dùng yêu cầu. Không suy từ technical candidate ra Human approval,
meaning/label preservation, certified operator hay official release.

`configs/perturbations/obfuscation_targets.yaml` là unified `v4/pre_release`, chỉ
chứa lifecycle, matching policy và53 `approved_targets` đúng thứ tự. Origin/ID/profile
được resolve từ trusted authority revision
`data/manifests/g2/obf53_prerelease_authority_v4_r2.json`, không từ YAML comments.
R2 giữ exact policy payload của `obf53_prerelease_authority_v4.json` và original
semantic seal; manifest gốc giữ nguyên làm historical evidence. Payload bind18
target review records,124 M9E lexical variant decisions,330 contextual records và
snapshot refs. Compaction không đổi technical eligibility hoặc release status. Authority
OBF35 v3 vẫn giữ nguyên:35 lexical consensus,105 subtype first-pass,17 observed
records,18 AI recommendations, nguyên văn reasons/restrictions và provenance.
Không tự xác nhận AI recommendations đã được Tín chấp thuận.

## Profile và guards

OBF18 dùng historical operator: full-boundary SEP, frozen single whole-grapheme
LEET và historical MASK. Inventory giữ cả initial/short MASK cho reproduction,
nhưng pre-release pool disable các form vi phạm current §21. M9E `uncertain`
vẫn HOLD, `rejected`/rule-excluded vẫn DISABLED. Form chưa có M9E lexical record
HOLD vì chưa xác định variant authorization. Case variants cùng NFC/casefold chỉ
được gộp lookup khi final verdict nhất quán; toàn bộ keys/reasons gốc được giữ.
Known negative contextual mappings bị chặn theo source ID hoặc exact NFC text
và offsets khi nguồn được đổi tên. Không dùng historical positive occurrence
làm contextual approval cho occurrence mới.

OBF35 dùng full-boundary SEP, frozen LEET và explicit `m9e_refined` MASK.
`SUITABLE_WITH_RESTRICTIONS` có thể vào technical pool nếu khách quan hợp lệ;
nguyên văn conditions được chuyển sang `PENDING_STAGE_J`. `UNCERTAIN` vẫn HOLD,
`NOT_SUITABLE` disabled, `NOT_APPLICABLE` không sinh variant. Observed CH!CH,
n*ng,bi.ến không trở thành generated certified forms.

Collision lookup NFC/casefold chạy trên toàn bộ bounded generated inventory53,
kể cả forms đang HOLD/disabled. Chặn mapping có chung surface với canonical khác,
giữ alternatives không collision. Bốn collision OBF35 cũ tiếp tục HOLD. Đây không
phải chứng minh global semantic uniqueness. Không dùng semantic/POS/label heuristic
để tạo contextual clearance.

## Runtime

```powershell
python -B -X utf8 scripts/05_run_eligibility.py --input <canonical-draft.csv> --output <technical.csv> --counts-output <counts.csv> --detectors obfuscation --obfuscation-mode obf53_prerelease
```

Có thể chỉ định `--obfuscation-unified-config <obfuscation_targets.yaml>`. Không
set global MASK override: loader resolve theo origin. Default v1,explicit v2 và
`v3_candidate` giữ nguyên. Đây là explicit pre-release, chưa là official default.

Loader kiểm SHA trước parse authority, duplicate keys, confined dependencies,
independent semantic seal, dependency bytes, snapshot bytes, scope và lifecycle.
Manifest path/byte hash được trusted loader pin; compact YAML không nhận authority
override. R2 bind exact compact YAML SHA và ordered canonicals; mỗi entry phải
khớp đúng một target record. Loader đối chiếu policy với old sealed authority và
giữ original seal để coordinated wrapper rehash không thể thay Human decisions.
Snapshot verbose v4 khớp original SHA `e87c4a6c…99f036` được giữ trong legacy
fixture; trạng thái1-byte bất thường lúc bắt đầu compaction được lưu riêng, không
được dùng như working behavior baseline. Receipts ghi resource SHA mới,revision
v4_r2 và prior YAML/authority refs; đây là representation-only change.
Không repin mapping_detector.py. Runtime không mở workbooks/Downloads/M9E CSV;
những đường dẫn đó là provenance. Old active YAML không phải dependency của
unified path: OBF35 được validate qua exact snapshot. Legacy callers vẫn cần các
filename cũ tới khi có migration và follow-up release/cleanup approval.

Common16 columns vẫn giữ, thêm target ID,canonical,origin/version,profile,
technical disposition,contextual validation và approval booleans false. Từng
generated form/output sentence và HOLD trace nằm trong JSON `review_note`.
Offsets là half-open Python codepoints trên NFC `canonical_text`; SHA raw input
riêng. Labels giữ nguyên. Không splice raw NFD bằng NFC offsets.

CLI primary CSV chứa cả HOLD/disabled traces. Counts CSV chỉ tính records có
nonzero technical variants ở nhánh OBF53. Count physical positions bằng
`position_id.nunique()` sau lọc, không cộng subtype/variant rows. Receipt
`.obf53_receipt.json` bind input/output/code/resource/authority và flags false.
Mixed TC/ABB/EL records giữ behavior và common16 values; columns OBF53 bổ sung
không cấp approval cho phenomena khác.

Không chọn position, sample source hay tạo benchmark trong module này. C3 Part1
vẫn chọn đúng một physical position cho `(source_id,phenomenon)` bằng approved
Stable Hash, chỉ giữ variants đã được Human approve ở bước benchmark sau này.

## Migration chưa được phép cleanup

Exact YAML snapshots nằm ở `tests/fixtures/obf53_legacy_20261024/`, SHA trong
authority, gồm cả v4 verbose trước compaction. Legacy v2 API tái lập với `target_config_path=<snapshot>`; OBF35 với
`load_obf35_resource(<snapshot>,mask_policy='m9e_refined')`. Hai active YAML cũ
vẫn tồn tại. Không thay default hoặc xóa chúng trước khi certification/release
blockers được xử lý và có explicit follow-up authorization. `CLEANUP_PENDING`.


## Scoped technical usage release — 2026-10-24

Giang đã APPROVE exact OBF53 technical-only scope và ACCEPT E1–E8. Release
`G2_OBF53_SCOPED_TECHNICAL_V4_20261024_R1` được đăng ký tại
[`data/manifests/g2/obf53_scoped_technical_release_v4_20261024_r1.json`](../../data/manifests/g2/obf53_scoped_technical_release_v4_20261024_r1.json).
Quyền sử dụng chỉ là **PRE-STAGE-H TECHNICAL ELIGIBILITY**: 53 identities,
257 ACTIVE technical mappings (56 OBF18 + 201 OBF35), giữ 100 HOLD, 27 DISABLED,
7 NOT_APPLICABLE và mọi collision guards. Contextual validation vẫn PENDING_STAGE_J.

Resource v4/pre_release vàauthority v4_r2 giữ exact approved bytes. New release
manifest là authority record riêng cho scoped technical usage; không rewrite
`release_authorized=False`/`default_runtime_authorized=False` trong sealed candidate
authorities hoặc receipts thành quyền benchmark/default. Explicit
`--obfuscation-mode obf53_prerelease` tiếp tục dùng profile theo origin; default
v1/historical giữ nguyên. Khi dùng technical scope này phải bind exact release
manifest và approved resource/authority/ACTIVE/code digests ghi trong manifest.

Focused release checks 106 PASS; historical 810 PASS/2 FAIL/1 ERROR/0 SKIP giữ nguyên
theo accepted qualifications. Complete historical certification vẫn PIN_BLOCKED.
Không có Human contextual approval,Official F/G/H/I/J,benchmark,Stage H sampling,
default production activation hoặc legacy cleanup authorization. Không suy
entire G2_RESOURCE_CLOSURE thành DONE. Hai old active YAML và snapshots vẫn giữ nguyên.
