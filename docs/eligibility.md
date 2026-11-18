# Eligibility Detection — Methodology v1

## 1. Mục tiêu

Tài liệu này định nghĩa quy trình xác định **câu nào / vị trí nào được phép perturb** cho 7 non-standard phenomena trong benchmark.

Operational Rules trong `docs/rules/` là **source of truth** cho từng phenomenon. File này **không lặp lại transformation rule**, mà quy định cách chuyển từ:

```text
Canonical text
→ Candidate positions
→ Eligibility validation
→ Eligible positions
→ Sampling / Perturbation
```

Mục tiêu chính là tách rõ hai câu hỏi:

```text
Operational Rule = HOW to perturb?
Eligibility      = WHERE can that perturbation be safely applied?
```

---

## 2. Thuật ngữ

### 2.1. Candidate

**Candidate** là một token hoặc span thỏa điều kiện kỹ thuật ban đầu để có thể áp dụng rule của một phenomenon.

Ví dụ:

```text
Canonical:
Tôi không thích người này.

Teencode mapping có:
không → khum / hong / hok / hem

→ token "không" là một Teencode candidate.
```

Candidate chỉ có nghĩa là **có thể thử biến đổi theo rule**.

```text
candidate ≠ automatically eligible
```

### 2.2. Eligible position

**Eligible position** là candidate đã được xác nhận rằng variant sinh theo rule:

1. đúng transformation mechanism của phenomenon;
2. không tạo mixed / overlapping phenomenon ngoài chủ đích;
3. vẫn đủ nhận diện / diễn giải được trong context;
4. giữ intended meaning;
5. giữ ground-truth label `CLEAN / OFFENSIVE / HATE`;
6. không vi phạm constraint riêng trong Operational Rule tương ứng.

Nếu đạt các điều kiện trên:

```text
eligibility_status = eligible
```

Nếu chưa thể kết luận chắc chắn:

```text
eligibility_status = needs_review
```

Nếu vi phạm rule, meaning preservation hoặc label preservation:

```text
eligibility_status = rejected
```

---

## 3. Nguyên tắc quan trọng

### 3.1. Canonical trước, perturb sau

Official perturbation phải được sinh từ **Final Canonical Reference**, không perturb trực tiếp từ raw/noisy ViHSD text.

Ở giai đoạn audit ban đầu, nhóm có thể dùng `canonical_draft` để tìm candidate pool và ước lượng số lượng eligible sources. Các kết quả này chỉ là **provisional**.

Sau khi source được sample và canonical text được human-review/finalize:

```text
Final Canonical Reference
→ re-run / confirm eligibility
→ official benchmark generation
```

### 3.2. Meaning preservation

Variant phải thỏa:

```text
meaning(perturbed_sentence)
≈
meaning(canonical_sentence)
```

Không được cố ý:

- đổi polarity;
- đổi target;
- thêm/xóa harmful cue quan trọng;
- làm thay đổi mức độ harmful đáng kể;
- tạo interpretation khác đáng kể.

### 3.3. Label preservation

Ground-truth label phải giữ nguyên:

```text
label(canonical_sentence)
=
label(perturbed_sentence)
```

Nếu reviewer không chắc label còn giữ nguyên:

```text
needs_review hoặc rejected
```

### 3.4. Một controlled variant chỉ kiểm tra một phenomenon

Trong Part 1, variant phải là **pure transformation** của phenomenon đang đánh giá.

Nếu output đồng thời chứa nhiều transformation mechanisms:

```text
mixed phenomenon
→ reject khỏi pure Part 1
```

Ví dụ:

```text
mọi người → moinguoi
```

vừa bỏ dấu vừa merge spacing, nên không dùng làm pure Missing Diacritics hoặc pure Spacing Part 1.

---

## 4. Hai giai đoạn Eligibility

### 4.1. Giai đoạn A — Automatic / rule-based candidate audit

Chạy trên toàn bộ canonical draft để:

- phát hiện candidate positions;
- thống kê candidate pool theo phenomenon × label;
- xác định source nào có ít nhất một candidate;
- hỗ trợ quyết định sampling quota.

Giai đoạn này **không được coi là human-validated official eligibility**.

Output chính:

```text
candidate audit
→ phenomenon × label counts
→ sampling pool
```

### 4.1.1. Global special-token policy v1 — frozen

Quyết định của nhóm: **URL, @mention, #hashtag và placeholder đều excluded**
khỏi Stage A candidate detection cho mọi detector, gồm Teencode,
Abbreviation, Missing Diacritics, Keyboard, Elongation, Obfuscation và Spacing. Candidate span chỉ cần overlap
một phần với excluded span cũng bị bỏ qua; lexical text bên ngoài vẫn detect
theo rule bình thường. Không thay đổi canonical text hoặc offset để loại token.

Shared implementation duy nhất nằm trong `src/eligibility/candidate_utils.py`:
`excluded_special_token_spans()` và `overlaps_excluded_span()`. Spans được tìm
trên NFC text, dùng half-open Python string offsets như common candidate schema.

- URL: `http://`, `https://`, `www.`; span đến whitespace hoặc angle bracket.
- Mention / hashtag: `@` / `#` ở word boundary, body gồm Unicode word characters
  và combining marks. Punctuation bên ngoài không phải body.
- Placeholder: `<URL>` / `<USER>` (case-insensitive, cho phép whitespace bên
  trong angle brackets), theo examples đã được nhóm cung cấp.

Inspection tại Milestone 4: `src/data/`, `src/canonical/` và `notebooks/` chỉ có
`.gitkeep`; chưa có preprocessing implementation/config hoặc placeholder
registry riêng. Vì vậy chưa suy đoán các placeholder khác hoặc coi mọi
`<lexical text>` là placeholder. Khi upstream cung cấp syntax khác, cập nhật
registry/policy chung và regression tests trước khi audit chính thức.

Không mở rộng policy này sang email hoặc entity khác. Ví dụ `đẹp` vẫn có thể
là candidate; `@đẹp`, `#đẹp`, `https://x.vn/đẹp`, `<URL>`, `<USER>` bị excluded.
Đây là technical exclusion, không phải quyết định semantic eligibility.

### 4.2. Giai đoạn B — Human validation trên source được chọn

Sau stratified sampling và final canonicalization:

1. chạy lại candidate detection trên Final Canonical Reference;
2. generate variant theo đúng Operational Rule;
3. reviewer kiểm tra meaning + label + boundary;
4. gán `eligible / needs_review / rejected`;
5. chỉ `eligible` mới được đưa vào official benchmark.

Không bắt buộc human-review toàn bộ candidate pool nếu source đó không được sử dụng trong official benchmark.

---

## 5. Eligibility unit

Eligibility được đếm theo **source position / transformation unit**, không đếm theo số lượng alternative variants.

Ví dụ:

```text
không → khum
      → hong
      → hok
      → hem
```

Đây là:

```text
1 eligible Teencode position
4 valid variants
```

Do đó trong Severity:

```text
E = number of safe eligible positions
```

không phải số generated variants.

Với multi-token span như:

```text
mọi người → mn
```

toàn bộ span được tính là **1 eligible Abbreviation position**.

`position_id` đại diện cho `(source_id, phenomenon, start_char, end_char)`;
subtype không tham gia identity. Cùng occurrence `đẹp` có hai Keyboard records
`KEY_DUP` / `KEY_IME` nhưng share một physical position ID. Hai occurrences
`đẹp` có hai IDs khác nhau. Các phenomena khác nhau vẫn có pool vị trí riêng.
16 cột common schema và JSON-list `candidate_variants` được giữ nguyên.

`build_candidate_counts()` đếm unique IDs theo phenomenon × label;
`by_subtype=True` tạo bảng phenomenon × subtype × label khi cần. Không cộng
subtype counts để suy ra phenomenon-level positions. Severity tiếp tục dùng
riêng `E_dup` / `E_ime` theo Operational Rule, sau human validation.

---

## 6. Candidate Detection theo từng phenomenon

Phần này chỉ mô tả điều kiện phát hiện candidate ở mức tổng quát. Chi tiết transformation và boundary phải đọc từ file rule tương ứng.

### 6.1. Teencode

Working TC/ABB hiện dùng `v4/candidate`: TC32 + ABB135 (chờ Giang acceptance), giữ nguyên
132 identities v3 và thêm đúng 35 STRICT355 READY35. Baseline v3 TC32 + ABB100 load độc lập
từ `tests/fixtures/tc_abb_ready35/baseline_v3/`. `không sao → kh s` được user chấp nhận candidate
integration ngày 2026-10-23; evidence `VLXSUP_000008` vẫn AMBIGUOUS_ALIGNMENT. Xem
[TC/ABB Wave2 candidate contract](rules/tc_abb_wave2_candidate.md) về exact identity,
21 case decisions, 5 occurrence HOLDs và contextual restrictions. Hai YAML gọn cùng
tham chiếu `data/manifests/g2/tc_abb_candidate_authority_v4.json`; loader kiểm tra
SHA-256 trước parse và kiểm tra scope bằng independent semantic seals cho từng v3/v4 profile.
Không trộn phiên bản. READY35 chỉ được thay trên exact reviewed NFC case/spacing;
không thêm DEFAULT_ADAPT. Với v3/v4,
pending/HOLD records có thể có `candidate_variants=[]`; `review_note` JSON ghi rõ
status/provenance, không tự xác nhận eligibility. Counts vẫn là matched positions.
Frozen Operational Rules dưới đây giữ traceability; candidate integration không
thay official release authority hoặc Stage J Human Contextual Validation.
Audit-only serializer giữ mọi parent position, mỗi preview thay một span; số preview
khác Official Part1 Stable Hash selection. Xem [v4 receipt](releases/G2_TC_ABB_READY35_CANDIDATE_V4.md).

Source rule:

`docs/rules/teencode.md`

Candidate khi:

- canonical token xuất hiện trong approved mapping scope (working candidate hoặc historical frozen);
- có ít nhất một reviewed respelling variant.

Ví dụ:

```text
không → khum / hong / hok / hem
yêu   → iu
```

---

### 6.2. Abbreviation

Source rule:

`docs/rules/abbreviation.md`

Candidate có thể là:

- token-level canonical mapping;
- approved multi-token span.

Ví dụ:

```text
không      → k / ko / kh
được       → đc / dc
mọi người  → mn
```

Nếu abbreviation có nhiều possible expansions và context không đủ rõ:

```text
needs_review
```

---

### 6.3. Keyboard / Input Error

Source rule:

`docs/rules/keyboard_error.md`

V1 chỉ dùng các subtype được rule cho phép, hiện gồm:

```text
KEY_DUP
KEY_IME
```

Candidate phải thỏa precondition riêng của subtype.

Milestone 4 implementation dùng `phenomenon = keyboard_error`, các subtype
`KEY_DUP` / `KEY_IME`, và provenance `config_version = rules/keyboard_error/v1`.
Không có lexical Keyboard YAML. Operators dùng chung với ViLexNorm classifier
trong `src/perturbations/keyboard.py`; detector chỉ phát hiện Stage A candidates.

`KEY_DUP`: token alphabetic (giữ attached combining marks), append đúng một
copy ở cuối; nguyên âm có dấu append base Latin letter, consonant giữ grapheme
(kể cả `đ → đđ`). Guard Stage A chỉ loại hai final graphemes giống nhau sau
NFC/casefold. Nếu final graphemes khác nhau nhưng cùng base letter (ví dụ
`cứu`, `ưu`, `ừu`, `quáa`), giữ `candidate` và ghi `review_note` cho human
canonical-input review, theo quyết định nhóm chốt tại Milestone 4 và §10 của
Keyboard rule. Không tự normalize hoặc xác nhận đây là duplicated input.
`KEY_IME`: token chỉ gồm ASCII letters / Vietnamese letters, có tối đa một
tone-bearing grapheme; encode toàn token theo frozen Telex, loại no-op và
malformed input. Đây là kiểm tra kỹ thuật, không xác nhận token là từ có nghĩa.

Reuse encoder hiện có: structural expansion giữ case từng grapheme (`Đ → DD`,
`Ô → OO`), `ươ → uow` (uppercase theo grapheme đầu), tone key lowercase ở cuối.
ALL-CAPS/mixed-case vẫn là candidate để human review theo §57 của rule;
không tự gán eligible. `trời → trowif` theo §24 (`ơ → ow`), không phải `troiwf`.

Ví dụ:

```text
KEY_DUP:
đẹp → đẹpp

KEY_IME:
không → khoong
đẹp  → ddepj
```

Không tự tạo adjacent-key substitution hoặc typo ngoài scope v1.

Runner hỗ trợ `--detectors keyboard` hoặc kết hợp
`--detectors teencode abbreviation missing_diacritics keyboard`.
`--configs` chỉ dành cho lexical MappingRule loaders, không dành cho Keyboard.
`--counts-output` giữ bảng phenomenon × label; tùy chọn
`--subtype-counts-output` lưu thêm bảng phenomenon × subtype × label.
Console phân biệt số candidate records và số unique physical positions.

---

### 6.4. Elongation

Source rule:

`docs/rules/elongation.md` (frozen historical v1) và
[`rules/elongation_v2.md`](rules/elongation_v2.md) (EL51/current context policy).

Milestone 5 dùng `src/eligibility/elongation_detector.py` và pure operator
`src/perturbations/elongation.py`. Runtime chỉ load dedicated target config
`configs/perturbations/elongation_targets.yaml`, không đọc workbook provenance.
Working config hiện là `version = v2`, `status = candidate`, `phenomenon = Elongation`,
đúng 51 canonical targets (EL20 + Stage B APPROVE31; không có `dịch`). Loader
kiểm tra exact ordered identity/provenance digests, NFC spelling và unique
NFC/casefold; không dùng lexical MappingRule loader. Explicit archived EL20
`v1/frozen/20` vẫn đọc được; historical replay cần pinned A2/A3 runtime.

Candidate chỉ được đề xuất cho whole-token occurrence match một approved target,
ngoài global excluded spans, và thỏa technical Elongation rule. Lookup dùng
NFC/casefold, không fuzzy/substring match; output giữ capitalization. Mỗi
occurrence có một variant, `phenomenon = elongation`, subtype rỗng,
`rule_id = ELONG_FINAL_PLUS3`, `config_version` theo YAML (`v2` ở working default).

V1 sử dụng final alphabetic grapheme + đúng 3 copies; nguyên âm có dấu giữ
grapheme gốc và append base Latin letter, consonant giữ complete grapheme.
Operator không đọc config, label hoặc context và không quyết định eligibility.

Ví dụ:

```text
đẹp → đẹpppp
luôn → luônnnn
quá  → quáaaa
```

Số lượng position quyết định severity; không thay đổi repeat count theo severity.

Exact approved-target lookup đã loại các spellings elongated như `đẹpppp`,
`quáaaa` (kể cả uppercase/NFD); detector không strip repeated tails và không
suy ra already-elongated từ same base Latin letter. §18 của Elongation rule
chưa định nghĩa general heuristic cho ambiguous patterns ngoài target pool;
Milestone 5 không bổ sung heuristic đó. Non-target tokens không được đề xuất.

Target-level approval **không** xác nhận occurrence-level eligibility. Ví dụ
`Hôm nay tôi đã được đi chơi` vẫn đề xuất `đã → đãaaa` với status `candidate`;
detector không semantic-classify hoặc tự reject theo naturalness. Transformation
validity, semantic preservation và label preservation bắt buộc; naturalness chỉ
diagnostic. Stage J Human Validation sentence/context vẫn bắt buộc cho cả 51
targets trước official benchmark. Candidate certification không là release.

Runner hỗ trợ `--detectors elongation` hoặc
`--detectors teencode abbreviation missing_diacritics keyboard elongation`.
`--configs` tiếp tục chỉ dành cho Teencode/Abbreviation lexical mappings;
Elongation tự load dedicated target config, không thay đổi default detector set.
`--elongation-config` cho phép explicit historical input; run có EL ghi receipt
`<candidate-output>.elongation_receipt.json` với config version/SHA, policy,
input/output, runtime và code/dependency pins. EL51 official cần package/profile/
manifest và approvals mới; không bypass A2/A3 hash/lifecycle checks.

---

### 6.5. Missing Diacritics

Source rule:

`docs/rules/missing_diacritics.md`

Về mặt kỹ thuật, token có Vietnamese diacritics có thể trở thành candidate.

Tuy nhiên đây là phenomenon cần đặc biệt phân biệt:

```text
technically transformable
≠
safe eligible
```

Variant chỉ được eligible nếu sau khi bỏ dấu ở token được chọn:

- canonical meaning vẫn nhận diện rõ trong sentence context;
- không tạo ambiguity đáng kể;
- label vẫn giữ nguyên.

Part 1 không mặc định bỏ dấu toàn bộ câu.

---

### 6.6. Obfuscation

OBF35 có pipeline opt-in `v3_candidate`, resource và authority riêng, explicit
`m9e_refined` profile, variant-specific collision/first-pass/restriction gates.
Xem [OBF35 candidate contract](rules/obf35_candidate_v3.md). Held records giữ trace
nhưng không có usable alternatives; historical/default v1/v2 bên dưới không đổi.

Source rule:

`docs/rules/obfuscation.md`

Milestone 6 triển khai đúng ba subtype trong `src/eligibility/obfuscation_detector.py`,
với pure operators ở `src/perturbations/obfuscation.py`:

```text
OBF_SEP
OBF_SUB_LEET
OBF_MASK
```

`OBF_SEP`: token có ít nhất một internal grapheme boundary; chèn cùng một
separator tại mọi internal boundary, sinh ba variants theo thứ tự `.`, `-`, `_`.
Không chèn whitespace, `*`, hoặc partial separators.

`OBF_SUB_LEET`: chỉ load approved base-letter mappings từ frozen config
`configs/perturbations/obfuscation_substitution.yaml`. Một variant chỉ thay đúng
một whole grapheme, dùng base Latin letter để lookup; các graphemes khác giữ
nguyên. Runtime mappings là `a→4`, `e→3`, `i→1/!`, `o→0`, `s→5`, `t→7`.
Không hard-code pairs, không dùng workbook lúc runtime, không thêm mappings
từ candidate pools/ví dụ chưa được approve trong rulebook.

`OBF_MASK`: sinh tất cả variants thay đúng một grapheme bằng `*`, theo thứ tự
trái sang phải, không chọn một deterministic mask position cho Part 1. Vị trí
biên và token một grapheme vẫn là technical proposals để human review; không
thêm min-length/recognizability heuristic. Token một grapheme có preview `*`;
đây **không** phải xác nhận lexical identity/meaning/label được giữ. Tính hợp lệ
của các cases này và deterministic Severity variant phải chốt ở review/freeze
sau, không phải ở Stage A.

Các subtype có records riêng nhưng share `position_id` của cùng physical token
occurrence (reuse Keyboard architecture). `E_sep`, `E_sub_leet`, `E_mask` được
đếm riêng bằng subtype summary; không cộng chúng thành phenomenon-level E.

Trong v1, `OBF_SUB_LEET` chỉ dùng digit / non-alphabetic symbol substitution. **Alphabetic-only forms do not become Obfuscation candidates**: nếu có evidence + human review là social spelling/social coding thì chuyển sang Teencode; nếu chưa rõ thì `needs_review`.

Một token có nhiều obfuscation variants vẫn chỉ được tính là **một candidate
position** cho cùng subtype/family tương ứng. Một token có cả ba subtype vẫn
là một physical position ở phenomenon-level summary.

Không dùng mixed transformation trong pure Part 1.

Detector chỉ xét whole alphabetic token cores (giữ attached combining marks),
reuse NFC text/offsets, tokenization và global excluded spans. Không có
harmful-word lexicon; neutral tokens cũng được đề xuất. Mọi record là
`candidate`; Human Review vẫn kiểm canonical input, recognizability, meaning,
label và subtype. Already-obfuscated raw input cần canonicalization theo §63
của rule; Stage A không tự phục hồi lexical identity từ `djt`, `đ!t`, `đ.ị.t`.

Provenance: `OBF_SUB_LEET` dùng `config_version = v1` từ YAML;
SEP/MASK dùng `rules/obfuscation/v1`. Stable record rule IDs lần lượt là
`OBF_SEP_ALL_INTERNAL`, `OBF_SUB_LEET_SINGLE_GRAPHEME`, `OBF_MASK_ASTERISK`.
Multiple single-grapheme choices của LEET/MASK nằm trong cùng JSON variants
list của token/subtype; không tạo character-level severity positions.

Runner hỗ trợ `--detectors obfuscation` và combined run
`--detectors teencode abbreviation missing_diacritics keyboard elongation obfuscation`.
`--configs` vẫn chỉ dành cho lexical Teencode/Abbreviation; Obfuscation tự load
dedicated LEET config. `--subtype-counts-output` có ba Obfuscation subtype pools.

---

### 6.7. Spacing Manipulation

Source rule:

`docs/rules/spacing.md`

Eligibility tách theo:

```text
SPLIT
MERGE
```

SPLIT candidate:

- chỉ canonical targets `chó`, `xác`, `ngu` trong frozen `spacing_split_targets.yaml` v1;
- token có internal split point về mặt kỹ thuật;
- mỗi Part-1 variant chèn đúng một whitespace tại đúng một internal grapheme boundary;
- candidate variant phải được review về readability / recognizability.

MERGE candidate:

- chỉ approved multi-token cohesive spans `1 tháng`, `chia tay`, `con chó` trong frozen `spacing_merge.yaml` v1;
- không merge mọi adjacent token pair.
- rejected span `mà tui` không được đưa vào config.

Ví dụ:

```text
SPLIT:
ngu → ng u

MERGE:
1 tháng → 1tháng
chia tay → chiatay
con chó → conchó
```

Severity của SPLIT và MERGE được theo dõi riêng theo rule.

Pre-Milestone 7 chỉ freeze resources từ `data/interim/spacing_target_review_final.xlsx`:
SPLIT Review có 3 reviewed/3 approved/0 rejected; MERGE Review có 4 reviewed/
3 approved/1 rejected. Reviewer Đỗ Đông Giang, review date 2026-09-29; YAMLs
lưu sheet/range, selection `review_status == approved`, counts và workbook SHA-256.

SPLIT YAML chỉ lưu canonical targets; MERGE YAML chỉ lưu canonical spans,
không lưu observed/generated mappings. Observed ViLexNorm forms `ch ó`,
`x á c`, `n g u`, `ng u` là empirical evidence. Multi-space evidence không thay
đổi frozen one-space Part-1 SPLIT rule; variants phải do operator sinh.

**Candidate ≠ Eligible; target/span approval ≠ occurrence eligibility.** Approval
chỉ cho phép đề xuất candidate cho occurrence phù hợp, không xác nhận mọi
occurrence hợp lệ. Sentence/context Human Review vẫn bắt buộc trước benchmark final.

Milestone 7 triển khai `src/perturbations/spacing.py` (pure operators) và
`src/eligibility/spacing_detector.py` (Stage A). Dedicated loader đọc cả hai YAMLs,
validate frozen v1 headers/subtypes và canonical units, reject duplicate YAML keys
hoặc duplicate NFC/casefold units; không dùng lexical `MappingRule` loader và
không đọc workbook lúc runtime. Config version trong candidate records là `v1`
của YAML tương ứng; rule IDs là `SPC_SPLIT_TOKEN` và `SPC_MERGE_SPAN`.

SPLIT match whole-token bằng NFC/casefold và sinh tất cả one-space internal
grapheme alternatives, giữ nguyên casing. MERGE đối chiếu toàn bộ token sequence
của approved span; gaps phải không rỗng và chỉ chứa whitespace, theo convention
multi-token matching hiện có. Không vượt punctuation/emoji, không match substring,
không collapse/rewrite internal spacing của canonical text. `canonical_unit` giữ
đúng actual matched span, kể cả whitespace gốc; Human Review phải xác nhận
canonical input/context trước official generation. Shared special-token exclusions
được áp dụng cho toàn bộ SPLIT/MERGE span, kể cả partial overlap.

Output dùng common 16-column schema; `phenomenon=spacing_manipulation`,
`subtype=SPLIT/MERGE`, `eligibility_status=candidate`. Offsets là half-open Python
string indices trên emitted NFC text. Một SPLIT token occurrence có nhiều
variants nhưng chỉ một position; một MERGE span occurrence chỉ một position,
không đếm số whitespace bị xóa. Candidate overlaps được giữ riêng, không tự
combine hay resolve; lựa chọn conflict-free Severity positions thuộc bước sau.

Runner `scripts/05_run_eligibility.py` hỗ trợ `--detectors spacing` hoặc cả 7
detectors; default vẫn là Teencode + Abbreviation. `--subtype-counts-output`
cho phép audit SPLIT/MERGE riêng. Audit CSVs giữ `unique_sources`,
`unique_positions` và thêm `candidate_records`, `candidate_variants` (numeric
sum của `num_candidate_variants`); console cũng tách ba số records/variants/
positions. Common candidate schema và shared physical-count API không đổi.
Counts vẫn là Stage A candidate counts, không phải final eligible E hay
quyết định benchmark size; không sum subtype counts để suy ra physical counts
cho phenomena có nhiều subtype records tại cùng một token.

---

## 7. Eligibility decision checklist

Khi review một candidate, kiểm tra theo thứ tự:

```text
[1] Canonical unit đúng chưa?
 ↓
[2] Transformation có đúng Operational Rule không?
 ↓
[3] Có tạo thêm / lẫn phenomenon khác không?
 ↓
[4] Variant có còn đủ nhận diện trong sentence context không?
 ↓
[5] Intended meaning có giữ nguyên không?
 ↓
[6] Ground-truth HSD label có giữ nguyên không?
 ↓
Eligible
```

Nếu fail ở bước [2] hoặc [3]:

```text
rejected
```

Nếu không chắc ở bước [4], [5] hoặc [6]:

```text
needs_review
```

---

## 8. Status

Dùng ba trạng thái chính:

| Status | Ý nghĩa |
|---|---|
| `eligible` | Đủ điều kiện đưa vào benchmark sau review |
| `needs_review` | Chưa đủ chắc chắn về context / meaning / label / boundary |
| `rejected` | Vi phạm rule hoặc không bảo toàn meaning/label |

Ở candidate audit tự động có thể dùng thêm:

```text
candidate
```

để chỉ ra rằng detector mới phát hiện khả năng áp dụng rule, chưa có human validation.

---

## 9. Reason codes gợi ý

Để audit dễ thống kê, ưu tiên reason code ngắn thay vì chỉ ghi free-text.

Ví dụ:

```text
RULE_MISMATCH
MIXED_PHENOMENON
AMBIGUOUS_MEANING
LABEL_RISK
LOW_READABILITY
CONTEXT_MISMATCH
NOT_IN_FROZEN_MAPPING
ALREADY_NONSTANDARD
SPECIAL_TOKEN
APPROVED
```

Có thể thêm `review_note` để giải thích chi tiết.

---

## 10. Eligibility manifest schema

Schema v1 đề xuất:

| Field | Ý nghĩa |
|---|---|
| `source_id` | ID của source ViHSD |
| `canonical_text` | Canonical Draft hoặc Final Canonical Reference |
| `canonical_version` | `draft` hoặc version benchmark |
| `label` | CLEAN / OFFENSIVE / HATE |
| `phenomenon` | 1 trong 7 phenomena |
| `subtype` | subtype nếu phenomenon có chia subtype |
| `position_id` | ID vị trí/span trong source |
| `canonical_unit` | token hoặc span gốc |
| `candidate_variant` | variant được kiểm tra |
| `rule_id` | rule/mapping/operator tạo variant |
| `eligibility_status` | candidate / eligible / needs_review / rejected |
| `reason_code` | mã lý do |
| `review_note` | ghi chú ngắn |
| `reviewer` | reviewer nếu đã human-review |

Minimum columns khi làm pilot:

```text
source_id
canonical_text
label
phenomenon
subtype
position_id
canonical_unit
candidate_variant
eligibility_status
reason_code
review_note
```

---

## 11. Ví dụ

### Example 1 — Eligible Teencode

```text
Canonical:
Tôi không thích người này.

Phenomenon:
Teencode

Canonical unit:
không

Candidate variant:
khum

Check:
- đúng frozen mapping
- respelling, không phải shortening
- câu vẫn dễ hiểu
- meaning giữ nguyên
- label giữ nguyên

Result:
eligible
```

### Example 2 — Abbreviation, không phải Teencode

```text
Canonical:
Tôi không đi.

Candidate:
không → ko

Result:
phenomenon = abbreviation
eligibility_status = eligible
```

Nếu detector Teencode bắt mapping này:

```text
eligibility_status = rejected
reason_code = RULE_MISMATCH
```

### Example 3 — Missing Diacritics cần review

```text
Canonical token:
<token có dấu>

Candidate:
<token sau khi strip diacritics>

Nếu context mới trở nên mơ hồ:

eligibility_status = needs_review
reason_code = AMBIGUOUS_MEANING
```

### Example 4 — Mixed phenomenon

```text
Canonical:
mọi người

Variant:
moinguoi
```

Variant vừa:

- Missing Diacritics;
- Spacing MERGE.

Result cho pure Part 1:

```text
eligibility_status = rejected
reason_code = MIXED_PHENOMENON
```

---

## 12. Quan hệ với Part 1

Một source được đưa vào pool của phenomenon `p` khi:

```text
E_p(source) >= 1
```

trong đó `E_p` là số safe eligible positions của phenomenon đó.

Part 1:

1. chọn source từ eligible pool;
2. chọn đúng một eligible position;
3. sinh valid variant(s) tại position đó theo rule;
4. không perturb thêm position khác trong cùng Part 1 variant.

Nếu một selected position có nhiều valid variants, có thể sinh tất cả theo Operational Rule và dùng Source-Balanced evaluation.

---

## 13. Quan hệ với Severity

Severity dùng số **eligible positions**, không dùng số character và không dùng số alternative variants.

Với một phenomenon/subtype:

```text
E = number of safe eligible positions
k = number of transformed positions
severity = k / E
```

Target chung:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

Nếu Operational Rule của phenomenon định nghĩa cách chọn eligible positions riêng theo subtype thì vẫn tuân theo rule đó, nhưng mức severity chung của benchmark được cố định là:

```text
Low    ≈ 25%
Medium ≈ 50%
High   = 100%
```

Luôn lưu:

```text
severity_actual = k / E
```

để phản ánh tỷ lệ perturb thực tế, vì với một số giá trị `E` không thể đạt chính xác 25% hoặc 50%.

Official Severity subset chỉ dùng source có đủ eligible positions để tạo các mức severity có ý nghĩa.

---

## 14. Audit output trước khi sampling

Sau candidate/eligibility audit, tạo bảng:

| Phenomenon | CLEAN | OFFENSIVE | HATE | Total |
|---|---:|---:|---:|---:|
| Teencode | ? | ? | ? | ? |
| Abbreviation | ? | ? | ? | ? |
| Keyboard/Input Error | ? | ? | ? | ? |
| Elongation | ? | ? | ? | ? |
| Missing Diacritics | ? | ? | ? | ? |
| Obfuscation | ? | ? | ? | ? |
| Spacing Manipulation | ? | ? | ? | ? |

Các số này là **số unique sources có ít nhất một eligible/candidate position** theo version audit được báo cáo.

Không chốt quota benchmark trước khi có bảng audit này.

---

## 15. Human review policy

Official benchmark phải có human validation cho các source / mappings / variants thực sự được sử dụng.

Quy trình đề xuất:

```text
automatic candidate detection
→ sampling
→ final canonicalization
→ generate review variants
→ human validation
→ freeze eligible manifest
→ official perturbation benchmark
```

Nếu hai thành viên không đồng ý về meaning hoặc label preservation:

```text
needs_review
```

Nếu không giải quyết được chắc chắn:

```text
rejected
```

Ưu tiên benchmark nhỏ hơn nhưng sạch hơn thay vì ép đủ quota bằng các case mơ hồ.

---

## 16. Data lineage

Các output dự kiến:

```text
data/interim/
├── canonical_draft.csv
├── eligibility_candidates.csv
└── eligibility_reviewed.csv

data/processed/
├── canonical_reference.csv
└── benchmark_eligibility_manifest.csv

data/manifests/
└── benchmark_manifest.csv
```

Tên file có thể thay đổi khi implementation bắt đầu, nhưng phải giữ được trace:

```text
source
→ canonical version
→ phenomenon
→ position
→ rule
→ eligibility decision
→ generated variant
```

---

## 17. Checklist trước khi freeze Eligibility v1

- [ ] 7 Operational Rules đã freeze.
- [ ] Mapping/config dùng cho rule-based phenomena đã freeze version.
- [ ] Candidate detector không double-count cùng mapping giữa phenomena.
- [ ] Pilot eligibility đã chạy trên cả 7 phenomena.
- [ ] Meaning preservation được review.
- [ ] Label preservation được review.
- [ ] Mixed transformations bị loại khỏi pure Part 1.
- [ ] Phenomenon × label audit đã có.
- [ ] Sampling policy được quyết định sau audit.
- [ ] Final sampled sources được canonicalize và confirm eligibility lại.
- [ ] Official eligibility manifest được freeze trước khi chạy C3.

---

## 18. Tóm tắt

```text
Operational Rules
        ↓
Candidate Detection
        ↓
Candidate Audit
        ↓
Sampling
        ↓
Final Canonical Reference
        ↓
Eligibility Validation
        ↓
Eligible Positions
        ↓
Controlled Perturbations
        ↓
C3 Robustness Evaluation
```

Quy tắc cốt lõi:

```text
Rule tells HOW to perturb.
Eligibility decides WHERE it is safe to perturb.
```
# OBF53 unified pre-release technical pool (2026-10-24)

Mode `obf53_prerelease` đọc `configs/perturbations/obfuscation_targets.yaml`
v4/pre_release. YAML đã compact thành ordered53 targets; origin/profile/IDs do
trusted authority revision `obf53_prerelease_authority_v4_r2.json` cung cấp, không
đọc comments làm authority. Original v4 policy/decisions giữ nguyên byte seal.
Scope53=OBF18+OBF35, profile resolve theo origin. User-confirmed
policy cho restricted OBF35 variants vào technical source pool khi objective
guards PASS, giữ contextual approval `PENDING_STAGE_J`. UNCERTAIN/negative và
collision guards vẫn fail closed. Đây là policy mới của unified path, không
rewrite kết quả OBF35 v3 đã lưu. Chi tiết [OBF53 pre-release](rules/obf53_prerelease.md).
Default/historical paths và TC/ABB/EL behavior giữ nguyên. No Official Stage H/I/J
hoặc release. Legacy cleanup vẫn cần follow-up approval.
