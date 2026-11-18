# TC/ABB Wave2 — working candidate resources

Current 2026-10-29: canonical YAMLs đã chuyển sang `v4/candidate` TC32 + ABB135,
thêm đúng ordered STRICT355 READY35 theo bounded authorization. Chờ Giang acceptance;
không cấp official release hoặc Stage J. Manifest hiện tại là
`data/manifests/g2/tc_abb_candidate_authority_v4.json`; v3 baseline được giữ nguyên,
YAML snapshots tại `tests/fixtures/tc_abb_ready35/baseline_v3/`. Closed loader hỗ trợ
hai profile riêng, từ chối cross-version mixing. Không đổi matcher/case/HOLD/operator.
35 ID mới chỉ dùng exact reviewed NFC base/spacing; không thừa hưởng adaptation của
identity cũ cùng target. Mọi người có `[mn,mng,mnguoi]` trên exact lowercase base.
Original source/Giang/Tín restrictions lưu riêng và labeled JSON string trong
`contextual_restriction_exact`, tiếp tục chuyển vào review_note.
Xem [implementation/QA receipt](../releases/G2_TC_ABB_READY35_CANDIDATE_V4.md)
về tests, audit-only coverage, byte pins và rollback. Phần sau giữ lịch sử v3.

Ngày 2026-10-23: cập nhật trực tiếp `teencode.yaml` và `abbreviation.yaml` trong
`configs/perturbations/`, version `v3`, status `candidate`. Không có production
YAML song song. Frozen v2 lịch sử được giữ nguyên trong A2
`G2_RESOURCES_V2_20261018_R1`, với profile/manifests/approvals và code pin gốc.

Working scope có TC32 và ABB100: 101 identities lịch sử nguyên vẹn + TC7/ABB24
Wave2. User quyết định ngày 2026-10-23 chấp nhận `G2M_UNIT_002004`
(`không sao → kh s`) cho candidate integration, giải quyết integration blocker
theo `HUMAN_ACCEPTED_CANDIDATE_INTEGRATION`. Lexical APPROVE và evidence
`VLXSUP_000008` AMBIGUOUS_ALIGNMENT giữ nguyên; không có evidence mining hoặc
chứng nhận joint release mới. Mapping baseline `không sao → ksao` giữ thứ tự trước
`kh s`. Restriction toàn cụm/meaning và Stage J vẫn bắt buộc trước release.

Grouped `mappings` giữ nguyên 101 canonical-key/variant pairs cũ và có 31 Wave2 pairs.
Hai YAML chỉ chứa `version`, `status`, `phenomenon`, minimal `provenance`,
`authority_manifest`, `mappings`. Một authority manifest chung tại
`data/manifests/g2/tc_abb_candidate_authority_v3.json` lưu đầy đủ reviewed canonical,
variant, mapping ID, provenance và contextual restrictions riêng từng identity;
đồng thời bảo toàn 21 case decisions và 5 occurrence HOLD records. Exclusions giữ
nguyên theo phenomenon: TC83 và ABB83 entries, tổng scoped166 / global unique83;
không deduplicate hai danh sách. `blocked_wave2_ids` hiện rỗng. Legacy field
`blocked_wave2_dispositions` giữ resolution của identity từng bị chặn: current
status RESOLVED, previous status BLOCKED_EVIDENCE, task SHA và nguồn disposition
lịch sử. Hai metadata trạng thái này phân biệt rõ current integration với lịch sử;
earlier audit/disposition outputs không sửa. Identity mới chỉ emit trên exact NFC
reviewed canonical, không được cấp DEFAULT_ADAPT hoặc contextual eligibility.

Hai YAML pin cùng actual manifest SHA-256. Loader resolve đúng đường dẫn trong
repository, từ chối traversal/symlink escape, kiểm tra bytes SHA trước JSON parse,
từ chối duplicate keys/schema/lifecycle sai, rồi tái lập internal candidate scope.
Independent scope/metadata seals phát hiện cả coordinated YAML+manifest tampering.
Hash chứng minh byte consistency, không chứng nhận Human Review identity hoặc
authorization. Manifest không chứa final YAML hashes để tránh circular hash;
final YAML hashes nằm trong receipt/QA. Không cần workbook, Downloads hoặc evidence
directory ở runtime. Paths trong provenance chỉ là historical lineage locators.

`Anh em` là YAML group duy nhất, chứa old `Anh em → A e` và new `anh em → ae`,
`anh em → anh e`. Match dùng case-insensitive group; case permission dùng exact
reviewed identity. Không lowercase reviewed identity để gộp approvals. Shared
variant `thg` ở `thằng`/`thường` giữ hai mapping IDs và source spans khác nhau;
collision không là blanket exclusion hoặc chứng nhận contextual disambiguation.

Candidate detector tái sử dụng A2 case mechanics: DEFAULT_ADAPT chỉ cho đúng
21 IDs được duyệt; identities khác chỉ có usable variant khi NFC occurrence bằng
exact reviewed canonical. Không tự cấp adaptation cho Wave2. Whitespace-flex
matcher vẫn định vị whole phrase; khác exact spacing/casing có thể để pending,
trừ khi identity đã có adaptation authority. 5 exact occurrence HOLDs không emit;
known source ID đổi text/label/hash/offset thì fail closed, kể cả không còn match.

Giữ common 16-column candidate schema và physical position IDs. Với working v3:

- `eligibility_status` luôn `candidate`.
- `candidate_variants` chỉ chứa alternatives qua mechanical case/HOLD gates.
  Pending/HOLD record có thể có `[]` và count0; không dùng nó làm generated variant.
- `review_note` là JSON: `emission_status`, exact identity details, pending IDs,
  nguyên văn contextual restriction, config SHA, original offsets và mechanical
  derived sentences. Trạng thái contextual eligibility/release vẫn false.
- Một record có thể vừa có usable alternatives của một số identities, vừa có
  identities khác pending. Chỉ alternatives thực có trong list được proposal.
- Counts đếm matched positions/sources, không phải Human Eligible hoặc emitted
  benchmark population. Không lấy counts để suy coverage cải thiện.

Whole-token/multiword boundaries, punctuation, NFC/case, special-token guards và
source labels được bảo toàn. 27 `REQUIRES_NEW_GUARD_OR_POLICY` của audit cũ không
tự chặn lexical candidate integration: exact semantic restrictions tiếp tục chờ
Stage J Human Contextual Validation. Không thêm sense/POS/NER classifier hoặc
scientific filtering rule. Mechanical tests không xác nhận meaning/label.

Candidate CLI ghi `.tc_abb_receipt.json` với config/version/status/count/hash,
code hashes, HEAD, runtime và input/output hashes, cùng authority manifest path/SHA.
Explicit archived frozen v2
vẫn đọc được bằng legacy loader; full historical run dùng compatible pinned code
và A2/A3 authority, không coi current HEAD là runtime lịch sử tương đương.

Official release loader/profile/hash/approval gates giữ nguyên, từ chối candidate
v3. Official frozen release sau này cần package/profile/manifest, approvals và
final code/config pins mới. Policy này không tự authorize F/G/H/I/J hoặc benchmark.
Audit diversity lịch sử vẫn overall FAIL do Git-index byte-integrity exception;
analytical PASS của audit không bị đổi thành overall PASS bởi task implementation.
