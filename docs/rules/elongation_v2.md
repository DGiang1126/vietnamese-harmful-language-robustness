# Elongation EL51 — candidate resource and current validation policy

Ngày quyết định nhóm: 2026-10-23. Giang và Tín đã xác nhận scope EL51 và
methodology dưới đây. Đây không phải quyết định frozen release.

## Resource hiện hành và lịch sử

`configs/perturbations/elongation_targets.yaml` hiện là `v2/candidate`, gồm đúng
20 targets EL20 theo thứ tự lịch sử, nối tiếp 31 Wave2 lexical APPROVE theo
Stage B. `dịch` vẫn UNCERTAIN và không nằm trong resource. Không có config
production EL song song. Provenance trong YAML phân biệt hai nguồn authority;
workbook Human Review không phải runtime dependency.

EL20 `v1/frozen` lịch sử có SHA-256
`7d928e513f009ac2eb33904464a684b79a5630d2735eb158d6e8c3eb40331066`.
Bản exact bytes nằm trong package A2 `G2_RESOURCES_V2_20261018_R1`, role
`operators.elongation.configs.target` của `fg_profile.json`, và fixture kiểm thử
`tests/fixtures/elongation_targets_v1.yaml`. Git pin A2/A3:
`7d9e0d08e9b1c93aba30848cdd4eac734452482d`. Full historical replay dùng đúng
package/profile/manifests, approvals và compatible pinned code; working HEAD
hiện tại không được coi là runtime A2/A3 tương đương bytes.

Loader mặc định đọc EL51, kiểm tra lifecycle, NFC canonical spelling, count,
unique NFC/casefold keys và exact ordered identity/provenance digests.
Loader vẫn đọc được explicit archived `v1/frozen/20` với legacy schema.
Candidate CLI hỗ trợ `--elongation-config` khi cần chỉ rõ historical input,
và ghi `<candidate-output>.elongation_receipt.json`: resource version/status,
config SHA, rule, context-policy version, code/dependency hashes, HEAD, runtime,
input/output hashes. Không dùng riêng HEAD hoặc DataFrame attrs làm receipt lưu trữ.

## Chính sách validation hiện hành

| Criterion | Vai trò |
| --- | --- |
| Transformation validity | REQUIRED |
| Semantic preservation, gồm recognizability và harmful cues | REQUIRED |
| CLEAN/OFFENSIVE/HATE label preservation | REQUIRED |
| Naturalness | DIAGNOSTIC ONLY |

Lexical APPROVE chỉ cho phép đề xuất candidate. Mọi occurrence của cả 51 targets
vẫn cần Human Validation theo sentence/context ở Stage J trước official benchmark.
Sense, grammatical function, referent, meaning và label phải được kiểm tra khi
liên quan. Không loại blanket 19 targets có contextual restrictions, không cần
semantic classifier trong detector. Không tạo human pass từ thiếu thông tin.
Naturalness thấp tự nó không là exclusion gate; nếu biến thể khó nhận diện đến
mức mất intended meaning thì semantic preservation vẫn không đạt.

## Đối chiếu Operational Rules lịch sử

Giữ nguyên bytes [`elongation.md`](elongation.md) làm authority lịch sử.
Trong workflow hiện hành, addendum này thay thế cách dùng naturalness làm gate:

| Dòng trong bản frozen v1 | Cách áp dụng hiện hành |
| --- | --- |
| 196, §6.2 item 5 | Ghi naturalness diagnostic, không mandatory exclusion |
| 237, ví dụ context không tự nhiên | Không reject chỉ vì naturalness; kiểm tra meaning/label riêng |
| 725, 737, flow readability/naturalness | Tách readability cần cho meaning khỏi naturalness diagnostic |
| 1117, validation checklist | Naturalness là observation riêng |
| 1289, decision checklist | Bỏ naturalness-only gate trong quy trình hiện hành |
| 1392, 1428, recognizability/naturalness | Recognizability phục vụ semantic preservation; naturalness diagnostic |

Không sửa các quyết định/reasons Human Review cũ hoặc relabel kết quả lịch sử.
Resource version và context-policy version được ghi riêng: đọc EL20 dưới policy
hiện hành không tự thay đổi hoặc chứng nhận lại protocol A2/A3 cũ.

## Operator, certification và release boundary

Giữ nguyên terminal +3: NFC lexical core giữ nguyên; final Vietnamese vowel
append ba base Latin copies đúng case, consonant append ba complete graphemes;
outer punctuation giữ nguyên. Case, whole-word boundaries, special-token guards,
NFC offsets, physical position IDs và candidate schema không đổi. Residual
combining grapheme có thể làm số codepoints tăng hơn 3. Detector không tự
normalize elongated spelling thành canonical target.

Certification script `scripts/certify_elongation_resource.py` thực thi 170 IDs
theo derived in-place matrix; fixtures giữ literal operator oracles từ readiness.
All 170 phải PASS, không FAIL/ERROR/SKIP/BLOCKED. Hash pins, source preservation,
receipt và negative authorization checks cũng phải đạt. Mechanical certificate
chỉ ràng buộc đúng bytes/runtime đã kiểm thử; không chứng nhận meaning/label của
mọi câu hoặc tự cho phép Stage J, sampling, official F–G/H/I/J hay benchmark.

`thật` giữ APPROVE với primary support `EL_B3_EVID_002375`.
`V2_VLN_PAIR_000140` chỉ xuất hiện trong disclosure/excluded-evidence fields,
không được dùng làm verified support. Giữ nguyên ba FAIL lịch sử và trạng thái
`FAIL_WITH_OPEN_EXCEPTION`; upstream repair được hoãn, không là mandatory repair
gate và không mở lại Human Review.

Official EL51 cần package/profile/manifest mới, approvals mới và committed final
code pins phù hợp. Old release gates phải từ chối active candidate hoặc code/hash
không khớp. Task implementation không thay đổi authorization, Frozen Stable Hash,
Part1 position selection, source-balanced evaluation hoặc model methodology.

## Technical Owner Acceptance — 2026-11-07

**EL51 Technical Closure — DONE.** Giang chấp nhận technical candidate
`v2/candidate` theo exact SHA-256
`e809eb3518ac3139aad727744bf83fb763fb4ee3ac1b962d517a3a810afb282f`.
Phạm vi là 51 targets theo thứ tự (20 EL20 + 31 Human APPROVE), với
`dịch` giữ UNCERTAIN và excluded. Scoped QA đạt 256/256 regression
PASS và 51/51 frozen Part1 tests PASS ở suite riêng. Certificate 23/10
và original hash được bảo toàn.

`thật` giữ primary support `EL_B3_EVID_002375`.
`V2_VLN_PAIR_000140` vẫn excluded khỏi verified support. Provenance
exception vẫn OPEN và ba Stage B FAIL lịch sử giữ nguyên.

G2 Resource Closure vẫn IN PROGRESS. EL51 vẫn là candidate,
`release_authorized=false` và contextual eligibility chưa được xác lập.
Official Stage H/I/J, C3 Part1, C5, dataset freeze và release cần thẩm quyền
riêng. Chưa xác lập C5 Train-only independence.

[Immutable Technical Owner Acceptance record](../../data/manifests/g2/elongation_owner_technical_candidate_acceptance_el51_20261107_r1.json).
