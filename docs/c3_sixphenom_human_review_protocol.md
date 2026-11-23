# C3 Six-Phenomenon Human Review Protocol

## 1. Purpose

Protocol này chuẩn bị Human Validation cho sáu phenomena còn lại của **C3 Part 1** sau khi Obfuscation đã hoàn tất. Giang và Tín kiểm tra linguistic/contextual validity, intended meaning preservation và ground-truth label preservation của từng generated variant occurrence.

**Candidate detection không đồng nghĩa với Human-Validated eligibility.** Match mapping, approved target/span hoặc thỏa deterministic operator chỉ cho phép đề xuất candidate; từng variant trong từng context vẫn cần quyết định của con người.

Protocol chỉ được áp dụng sau khi coverage và resource version cho đợt review đã được chốt. Việc soạn protocol không phụ thuộc kết quả coverage audit đang chạy và không chốt coverage, quota hoặc resource version thay cho nhóm.

Nguồn methodology cho linguistic checklists chỉ gồm sáu rulebooks:

- [Teencode](rules/teencode.md).
- [Abbreviation](rules/abbreviation.md).
- [Missing Diacritics](rules/missing_diacritics.md).
- [Keyboard / Input Error](rules/keyboard_error.md).
- [Elongation](rules/elongation.md).
- [Spacing Manipulation](rules/spacing.md).

Riêng Raw → Canonical input gate được làm rõ bởi [Canonicalization Rule 06a](canonicalization_guidelines.md#rule-06a--controlled-semantic-equivalent-expansion-for-ambiguous-slang), addendum `Rule06a-v1` ngày 2026-10-29 do Giang xác nhận (xem §6.1). Đây không phải rulebook phenomenon mới, sign-off riêng của Tín/giảng viên hoặc authorization thực hiện Stage I/J.

Workflow tham khảo M9E qua [review preparation](../scripts/prepare_obfuscation_m9e_review_data.py), [reconciliation/adjudication preparation](../scripts/prepare_obfuscation_m9e_adjudication.py) và [finalization](../scripts/m9e_finalize_obfuscation.py): reference columns bất biến, decisions ban đầu trống, hai review được đối chiếu, disagreement cần joint decision, final eligible set chỉ giữ rows đã duyệt. Không chuyển các tiêu chí riêng của Obfuscation như MASK/LEET/SEP, lexical-review gate hoặc historical reuse sang sáu phenomena này.

Đây là tài liệu hướng dẫn đợt review tương lai. Tài liệu không sửa rulebook, implementation, detector, config hoặc frozen data; không thực hiện review actual candidates hay model inference.

## 2. Scope

Chỉ dùng sáu canonical phenomenon IDs:

| Phenomenon ID | Phạm vi review | Subtype nếu có |
| --- | --- | --- |
| `teencode` | Một canonical token và frozen respelling variant | Không có |
| `abbreviation` | Một canonical token hoặc multi-token span và frozen shortening variant | Không có |
| `missing_diacritics` | Một canonical token được full-token stripping | Không có |
| `keyboard_error` | Một canonical token và controlled input-error variant | `KEY_DUP`, `KEY_IME` |
| `elongation` | Một occurrence của approved canonical target và final-character +3 variant | Không có |
| `spacing_manipulation` | Một approved token SPLIT hoặc approved cohesive-span MERGE occurrence | `SPLIT`, `MERGE` |

Không đưa Obfuscation, resource expansion, taxonomy revision hoặc Part 2 Severity vào đợt review này. Ví dụ minh họa trong rulebooks không tự động mở rộng frozen target/span/mapping lists.

## 3. Review Unit

Một review item là **một contextual generated variant occurrence**: một variant được tạo bằng đúng một transformation tại một physical position trong một Canonical Reference cụ thể.

Item tối thiểu gắn với:

```text
source_id
phenomenon
subtype (nếu có)
canonical_text
label
matched_surface
position_id
start_char
end_char
variant
generated_variant_sentence
rule_id
config_version
```

`review_id` nhận diện riêng từng item. Cùng canonical expression xuất hiện ở hai positions hoặc hai sources là các occurrences khác nhau. Các alternative variants tại cùng position cũng là các review items riêng; approval của một variant không tự động duyệt các alternatives. Target/mapping approval không thay thế contextual occurrence review.

Reference phải trace được đúng span trong canonical text. Theo convention reconstruction của M9E, offsets là zero-based với `end_char` exclusive:

```text
matched_surface = canonical_text[start_char:end_char]
generated_variant_sentence = canonical_text[:start_char] + variant + canonical_text[end_char:]
```

Đây là đối chiếu lineage, không phải tiêu chí linguistic mới. Mỗi preview chỉ thay một position, giữ các phần còn lại của câu. Preview phục vụ review chưa phải official Part 1 selection.

Clean review set phải giữ các occurrences/alternatives trong phạm vi resource version đã chốt, trước khi chọn official position. **Không chạy Stable Hash và không cắt xuống một selected position ở bước này.**

## 4. Review Schema

### Immutable reference fields

Reviewer không được sửa các fields sau:

```text
review_id
source_id
phenomenon
subtype
canonical_text
label
matched_surface
position_id
start_char
end_char
variant
generated_variant_sentence
rule_id
config_version
```

`subtype` để trống nếu phenomenon không có subtype; không tự tạo subtype mới. `label` giữ nguyên giá trị và encoding của reference set. `config_version` ghi version đã chốt; deterministic phenomena vẫn phải trace được operational rule/version, không cần tạo YAML để đồng nhất schema.

Nếu phát hiện reference sai, reviewer ghi vấn đề vào reason; không tự sửa canonical text, label, offset, variant hoặc version. Lỗi reference phải được xử lý trước finalization, đối chiếu lại với clean set như workflow M9E.

### Reviewer-editable fields

Chỉ bốn fields:

```text
reviewer_decision
reviewer_reason
reviewer
review_date
```

Tất cả bắt đầu trống trong clean template. `reviewer` ghi Giang hoặc Tín ở bản tương ứng; `review_date` là ngày thực hiện review. Reason ghi rulebook/section và nhận xét về đúng occurrence, nhất là khi chưa chắc hoặc có constraint không đạt.

Protocol dùng tên chung theo schema được yêu cầu. M9E contextual sheet dùng `contextual_review_decision`, `contextual_review_reason`, `reviewer`, `review_date`; hai tên đầu tương ứng với `reviewer_decision`, `reviewer_reason` ở đây. M9E `occurrence_id` và `final_canonical` tương ứng với `review_id` và `canonical_text`. Semantics, tính bất biến và giới hạn bốn editable fields được giữ nhất quán; tài liệu không đổi tên cột trong scripts/workbooks hiện có.

## 5. Decision Values

Chỉ dùng ba values cho reviewer decision và final decision:

| Value | Semantics |
| --- | --- |
| `eligible` | Reviewer xác nhận occurrence đúng phenomenon/subtype và rule/resource đã chốt, hợp lệ trong context, giữ intended meaning và label, đáp ứng checklist riêng của phenomenon. |
| `uncertain` | Reviewer chưa chắc về taxonomy, recognizability/interpretability, context, meaning hoặc label; cần thảo luận dựa trên rulebook. Chưa phải Human Approval. |
| `rejected` | Occurrence không đạt operational constraints, ngoài scope/resource cho phép, hoặc thuộc trường hợp rulebook yêu cầu loại, bao gồm không bảo đảm label preservation theo rule tương ứng. |

Semantics này kế thừa M9E và status policies của [Missing Diacritics §§30–31](rules/missing_diacritics.md), [Keyboard §§61–62](rules/keyboard_error.md), [Elongation §§33–34](rules/elongation.md), [Spacing §§44–45](rules/spacing.md), cùng các uncertainty/rejection constraints của Teencode và Abbreviation.

`candidate` là trạng thái upstream, không phải reviewer decision. Các cách ghi `needs_review`, `reject` hoặc `not_eligible` trong nguồn không tạo thêm decision class trong protocol này. Khi rulebook ghi `uncertain / reject`, không tự đặt một ngưỡng mới để phân định; reviewer nêu rõ phần chưa chắc hoặc constraint không đạt. Các rule yêu cầu reject vì label không thể bảo đảm vẫn được giữ nguyên.

## 6. Common Eligibility Principles

Các nguyên tắc chung được tổng hợp từ eligibility, meaning/label constraints và exclusivity rules của sáu rulebooks:

1. **Correct phenomenon/rule:** transformation đúng cơ chế, unit và subtype nếu có; dùng mapping/approved target/span hoặc deterministic operational rule của version đã chốt.
2. **Canonical expression remains recognizable:** người đọc hiểu được lexical expression/intended meaning trong generated sentence. Với Teencode và Abbreviation, điều này dựa trên convention và context, không yêu cầu giữ nguyên chữ hay dùng độ khó đọc để phân loại taxonomy.
3. **Intended meaning preserved:** không tạo interpretation khác đáng kể, đổi target/polarity hoặc xóa harmful cue. Áp dụng chi tiết theo từng rulebook, không suy ra mọi thay đổi sắc thái đều bị cấm.
4. **Ground-truth label preserved:** generated sentence vẫn phù hợp với cùng nhãn `CLEAN / OFFENSIVE / HATE`; không sửa nhãn để hợp thức hóa variant.
5. **Contextual validity:** đọc cả canonical sentence và generated sentence, không chỉ xét cặp từ. Resource-level approval hoặc khả năng biến đổi kỹ thuật không quyết định occurrence eligibility.
6. **No unintended mixed transformation/taxonomy conflict:** mỗi generated pair thuộc một primary phenomenon; không thêm operator của phenomenon khác hoặc double-count pair.

Nguồn: Teencode §§4, 11–14; Abbreviation §§4, 8–10, 12–15; Missing Diacritics §§6–9, 28–30; Keyboard §§10–11, 28–34, 61; Elongation §§6, 12–21, 32–33; Spacing §§6, 13, 15–25, 43–45.

Không dùng một chuẩn naturalness hay lexical uniqueness chung cho cả sáu phenomena. Đặc biệt, approved shorthand `được → dc` vẫn là Abbreviation khi đã review/freeze theo rulebook; output không dấu tự nó không chứng minh mixed transformation. Elongation được phép tăng expressive emphasis nếu core meaning và label giữ nguyên.

### 6.1. Stage J với semantic-equivalent canonical expansions — Rule06a-v1, 2026-10-29

Đây vẫn là **occurrence-level Stage J protocol**, không phải Stage I canonical review. Ngoại lệ [Rule 06a](canonicalization_guidelines.md#rule-06a--controlled-semantic-equivalent-expansion-for-ambiguous-slang) chỉ cho phép Stage I chấp nhận một evidence-supported semantic-equivalent expansion khi không xác lập được exact literal author wording; không miễn meaning/harmfulness/label preservation.

1. Stage J chỉ nhận **Canonical References đã được Stage I phê duyệt**. Canonical Draft, lexical mapping APPROVE hoặc structural QA không đủ thay Stage I.
2. Stage I acceptance phải trace được Raw → selected canonical sentence, evidence/provenance, alternatives, actual Human decision và restrictions theo Rule 06a. Dẫn sidecar/reference như immutable lineage; không tự thêm cột hay reviewer input vào schema §4.
3. Stage J review **actual canonical → perturbed occurrence** tại đúng source/position/variant, không review lại lexical mapping chung thay cho occurrence.
4. Reviewer xét selected canonical meaning và, khi cần, original raw intent/canonicalization evidence. Không cần biết đúng literal words tác giả định viết, nhưng phải bảo vệ được semantic/contextual compatibility và intended meaning của occurrence; không suy author intent thành verified fact.
5. Perturbed sentence phải giữ intended meaning, target/person/group, relevant harmful cues, harmfulness/profanity intensity và original label. Phân biệt expressive emphasis được rulebook cho phép với thay đổi harmful/profanity interpretation; ngoại lệ canonicalization không nới lỏng checklist riêng của phenomenon.
6. Common slang surface có nhiều plausible expansions **không tự động invalid** chỉ vì chưa biết exact expansion; ambiguity về literal wording khác ambiguity về meaning/label.
7. Common slang surface cũng **không tự động safe** vì mapping đã lexical APPROVED hoặc Stage I đã chấp nhận canonical. Lexical APPROVE không cấp case adaptation, unrestricted contextual perturbation hay official release; giữ exact case/HOLD authorities.
8. Nếu ambiguity tạo materially different meanings, profanity interpretation hoặc label risk không giải quyết được, dùng đúng existing `uncertain` / `rejected` occurrence decisions theo §§5, 7.2 và rulebook; không đưa unresolved occurrence vào eligible set. Các rule yêu cầu reject vì không bảo đảm label vẫn nguyên hiệu lực.
9. **Phát hiện và công bố potential label collisions:** đối chiếu các actual generated texts; khi identical perturbed text đến từ differently labeled sources, giữ source IDs, labels, canonical references và raw/canonicalization evidence để kiểm tra. Ghi vấn đề qua reason và linked audit record, không đổi decision enums/schema. Không tự chấp nhận các contradictory labeled outputs vào official benchmark khi collision chưa được giải quyết; không relabel, sửa reference hoặc tự chọn một source để che collision. Bổ sung này không đặt text-normalization/dedup/tie-break algorithm mới.
10. Stage J không được retroactively legitimize một Stage I canonicalization không hợp lệ. Ghi reference/lineage issue và giữ finalization chờ xác minh upstream theo §§4, 9–12; không tự sửa canonical, label hoặc frozen Human decisions tại Stage J.

Stage I Raw → Canonical fidelity và Stage J Canonical → Perturbed fidelity là **hai validation gates độc lập**; cả hai vẫn tách khỏi lexical mapping validity và official benchmark release/eligibility. Không tự normalize mọi slang, chọn expansion theo label đơn lẻ hoặc tăng coverage/model performance. Không sửa frozen Pilot200 hoặc chạy official review chỉ vì addendum này được ghi vào tài liệu.

Giữ nguyên Part 1: review tất cả candidate occurrences trước Stable Hash; sau Human Validation chỉ chọn một physical position cho mỗi `(source_id, phenomenon)`, giữ mọi Human-approved valid variants tại position đó; không Cartesian expansion giữa positions và không model-performance-driven selection. Bốn reviewer-editable fields, review IDs, independent reviewer procedure và existing decisions không đổi.

## 7. Per-Phenomenon Review Checklist

### 7.1 Teencode

Nguồn: [teencode.md](rules/teencode.md), §§1–4, 6–13, 15–16, 21.

- **Eligibility/resource:** một token ở dạng canonical, có trong mapping đã review/freeze, variant là respelling/social coding hợp lệ của mapping. V1 chỉ token-level, không multi-token Teencode. Giữ các phần còn lại của câu và capitalization khi phù hợp theo §9.
- **Boundary với Abbreviation:** dùng structural form `S(x)` = lowercase + bỏ dấu tiếng Việt + bỏ whitespace cho multi-token span, chỉ để so taxonomy. Subsequence đúng thứ tự và giữ initial anchor là structure-preserving shortening candidate; không nhận làm Teencode. Structure-breaking cần evidence social spelling/social coding; không tự coi mọi structure-breaking string là Teencode.
- **Evidence/invalid cases:** không suy từ phát âm giống nhau rằng variant hợp lệ. `hông`, `hăm`, `hơm` phải được review từng mapping trước khi đưa vào resource; `vô → zô` chỉ là ví dụ taxonomy, không tự thêm vào frozen mapping. Không đặt minimum frequency threshold; frequency chỉ hỗ trợ evidence (§§6–8).
- **Boundary khác:** pure diacritic stripping thuộc Missing Diacritics; input-error operator thuộc Keyboard; whitespace manipulation thuộc Spacing; digit/symbol substitution, non-whitespace separator hoặc masking thuộc Obfuscation. Alphabetic-only social coding có evidence có thể là Teencode; unsupported/possible typo để `uncertain`, không tự reclassify hoặc sửa resource.
- **Meaning/context:** respelling phải giữ lexical meaning trong chính context này; không thêm meaning, xóa harmful cue quan trọng, đổi target/polarity hoặc mức harmful đáng kể. Interpretation thay đổi đáng kể không hợp lệ; chưa chắc ghi `uncertain`.
- **Label/invalid input:** giữ cùng label; có nguy cơ đổi label hoặc không bảo đảm label preservation thì `rejected` (§§11.7, 13). Token đã non-standard như `khum` không dùng làm canonical input để perturb tiếp (§11.8).

Độ dễ/khó đọc không phải criterion chính để phân loại Teencode với Abbreviation. Approval của một lexical mapping không tự bảo đảm tất cả occurrences hợp lệ.

### 7.2 Abbreviation

Nguồn: [abbreviation.md](rules/abbreviation.md), §§1–5, 7–18, 23.

- **Eligibility/resource/unit:** canonical token hoặc lexical multi-token span phải nằm trong reviewed/frozen abbreviation mapping. Cả hai unit được phép; một multi-token span là một transformation unit. Variant phải là shortening/compression được resource cho phép; không tự xóa ký tự tùy ý.
- **Structural boundary:** `S(variant)` phải là subsequence đúng thứ tự của `S(canonical)` và giữ initial anchor, đồng thời không thuộc deterministic phenomenon khác. Variant ngắn hơn chưa đủ: `không → hong` mất initial anchor nên không thuộc Abbreviation. Structural normalization chỉ dùng so taxonomy, không thay reference/model input.
- **Missing Diacritics distinction:** `không → ko` và `được → dc / đc` là shorthand mappings nếu đã review/freeze, không loại chỉ vì output không dấu. `không → khong` là systematic diacritic removal, thuộc Missing Diacritics (§8).
- **Context/expansion:** nếu abbreviation có nhiều expansions, context phải xác lập semantic/contextual compatibility với **selected, Stage-I-approved canonical meaning** (§§9–10). Với Rule 06a/§6.1, không đòi biết exact literal author wording, nhưng intended meaning, harmfulness/profanity intensity và label vẫn phải được bảo vệ; common surface không tự là lý do reject hoặc approval. Variant một ký tự như `k` được phép khi mapping đã freeze, context đủ rõ, meaning và label giữ nguyên. Không đặt yêu cầu độ dài tối thiểu hay frequency threshold mới; nếu semantic/label preservation không xác lập được thì vẫn `uncertain / rejected` theo rule tương ứng.
- **Meaning/label:** không đổi target/polarity, xóa harmful cue, thêm meaning hoặc tạo interpretation khác đáng kể. Chưa chắc meaning ghi `uncertain`; có nguy cơ đổi label hoặc quá mơ hồ đến mức không bảo đảm label thì `rejected` (§§12.8, 13–14).
- **Invalid/boundary cases:** structure-breaking social spelling thuộc Teencode; pure stripping thuộc Missing Diacritics; typing-error operator, symbol/separator masking và whitespace-only merge thuộc phenomena tương ứng. Arbitrary deletion ngoài frozen mapping không hợp lệ; ambiguous expansion xử lý `uncertain / rejected` theo §§10, 12.7.
- **Occurrence integrity:** mỗi preview chỉ thay đúng một token/span, giữ nguyên các positions khác theo §16; capitalization khi phù hợp theo §11. Không kết hợp spans trong cùng Part 1 preview.

Checklist này theo rulebook Abbreviation; không áp dụng giới hạn token-only của Teencode.

### 7.3 Missing Diacritics

Nguồn: [missing_diacritics.md](rules/missing_diacritics.md), §§2–20, 28–31, 35–36.

- **Operator/unit:** một canonical token, `strip(token) != token`. Full-token stripping loại toàn bộ tone marks và vowel-form diacritics, gồm `đ → d`, `Đ → D`; không cần lexical variant mapping. Một token tạo đúng một deterministic variant.
- **Integrity:** capitalization, punctuation, whitespace và các token khác giữ nguyên. Không dùng partial-stripping forms hoặc no-op `strip(token) == token` (§§10–11, 17–19).
- **Interpretability/context:** đọc generated sentence từ chính sample/comment; không cần conversation history hoặc thông tin ngoài row (§2). Người đọc vẫn nhận ra intended meaning một cách hợp lý, câu đủ dễ hiểu và không có ambiguity quá mức.
- **Ambiguity distinction:** không yêu cầu unaccented form có duy nhất một possible lexical interpretation (§7). Có nhiều lexical expansions tự nó không phải lý do reject; quyết định dựa trên context của câu sau single-token stripping. Nếu meaning chưa chắc hoặc dễ hiểu thành nội dung khác, ghi `uncertain / rejected` theo §§7–8, 20, 28.8.
- **Meaning/label:** không đổi chủ thể/đối tượng, polarity, hành động chính, thêm meaning, xóa harmful cue, đổi mức harmful đáng kể hoặc tạo interpretation khác rõ rệt. Label phải giữ nguyên; khi interpretation khiến label không còn chắc chắn, variant không được dùng (§9).
- **Invalid/boundary cases:** shortening như `không → ko`, respelling, thêm/lặp/đảo ký tự, separator masking hoặc spacing manipulation không phải pure stripping. Mixed form như `không → kooo` không hợp lệ cho phenomenon này. Pure stripping pair không double-count ở Teencode/Abbreviation/Keyboard (§§12–16, 28–29).

Không lấy ví dụ bỏ dấu toàn câu hay combination validation trong rulebook làm yêu cầu cho Part 1 occurrence review.

### 7.4 Keyboard Error

Nguồn: [keyboard_error.md](rules/keyboard_error.md), §§2–11, 12–34, 36–45, 55–64.

**KEY_DUP**

- Một canonical lexical/alphabetic token, final alphabetic grapheme xác định được, chưa duplicated/elongated, không thuộc excluded special token; variant phải làm surface thay đổi (§9).
- Chỉ duplicate final alphabetic grapheme **đúng một lần**. Không duplicate arbitrary internal/initial character hoặc thêm nhiều copies. Final accented vowel giữ grapheme gốc và append một base Latin letter, ví dụ `quá → quáa`, không `quá → quáá` (§§3–7).
- Kiểm canonical-input ambiguity theo §10: hai final graphemes giống nhau sau NFC/casefold thuộc repeated-input guard. Hai graphemes khác nhau nhưng cùng base như `cứu`, `ưu`, `ừu`, `quáa` không tự reject bằng base-letter comparison; Human Review phải xác nhận input có thực sự canonical hay đã duplicate. Không tự normalize reference; chưa chắc ghi `uncertain` và reason.
- Người đọc vẫn nhận ra canonical token, câu reasonably understandable, giữ meaning và label, không tạo interpretation mới đáng kể (§§10–11).
- Giữ boundary operational: `+1` là KEY_DUP, `+3` là Elongation; không suy đoán intention ngoài đời chỉ từ output và không double-count (§§8, 34).

**KEY_IME**

- Một lexical Vietnamese token encode được bằng frozen canonical Telex encoder, output khác canonical surface, không rỗng/malformed, không thuộc excluded special token (§27).
- Encode **toàn bộ token** thành đúng một frozen raw representation, không partial encoding, alternative typing order hoặc VNI (§§12–14, 20–21, 26).
- Đối chiếu frozen structural mapping `đ→dd`, `ă→aw`, `â→aa`, `ê→ee`, `ô→oo`, `ơ→ow`, `ư→uw`; special cluster `ươ→uow`. Tone keys sắc/huyền/hỏi/ngã/nặng là `s/f/r/x/j`, append ở cuối token; ngang không thêm (§§15–18, 22–24).
- Ví dụ kiểm rule: `không → khoong`, `đẹp → ddepj`, `người → nguowif`. Observed raw form như `khongo` không tự thành official generated KEY_IME variant.
- Canonical token vẫn recoverable, cả sentence reasonably understandable, giữ intended meaning và label. Raw form quá khó hiểu xử lý `uncertain / rejected` theo §28.

**Chung cho Keyboard**

- Canonical Reference phải NFC, xử lý grapheme đúng; giữ punctuation và deterministic case policy. ALL-CAPS/unusual mixed-case dùng human review hoặc loại nếu ambiguous theo §57, không tự invent case policy.
- Không automatic perturb URL, mention, hashtag, emoji hoặc special placeholder (§59); không perturb tiếp noisy raw form (§60).
- Adjacent-key substitution, character deletion/transposition, random insertion, whitespace/punctuation typo và VNI ngoài scope v1. `khong` từ stripping thuộc Missing Diacritics; social spelling thuộc Teencode; shorthand thuộc Abbreviation; whitespace-only thuộc Spacing; explicit symbol/masking thuộc Obfuscation (§§29–41).
- Mỗi item chỉ một subtype operation. Hai subtype variants cùng token được review riêng, vẫn là một physical position; không combine KEY_DUP + KEY_IME và không chọn position riêng theo subtype (§§42–45).

### 7.5 Elongation

Nguồn: [elongation.md](rules/elongation.md), §§1–23, 31–35, 38–39.

- **Approved target:** occurrence phải match approved canonical target của `elongation_targets.yaml` ở version đã chốt. Rulebook §6.3 ghi frozen v1 có 20 approved targets: `nào, này, nữa, ơi, với, cay, dài, đã, đau, đây, đẹp, đi, điên, gì, luôn, nha, quá, sao, thôi, vãi`. Các targets rejected `dụng, học, lạ, mùa, ta, yên` không thuộc resource. Danh sách này ghi nhận rulebook hiện tại, không phê duyệt resource version mới.
- **Target approval/context:** target-level approval chỉ cho phép đề xuất candidate; vẫn phải review occurrence. Với `đã`, expressive use và grammatical use có thể có quyết định khác theo context (§6.3). Observed variants chỉ là evidence, không thay operator.
- **Operator/integrity:** một canonical token chưa elongated, có final alphabetic grapheme phù hợp, ngoài excluded special-token spans. Append **đúng ba copies** ở cuối; giữ original accented vowel và append base-letter copies, hoặc copies của final consonant. Giữ case, punctuation, các ký tự/token khác; không lặp internal character tùy ý (§§3–11, 18).
- **Recognizability/naturalness:** canonical lexical item còn nhận diện được, sentence understandable và output tương đối tự nhiên đối với cách viết social media trong context này (§§6.2, 23, 33). Không nhận mọi technically repeatable token.
- **Meaning/label:** không đổi lexical meaning, polarity, target, xóa harmful cue hoặc tạo từ khác rõ rệt. Có thể tăng expressive emphasis; không yêu cầu pragmatic intensity hoàn toàn giống canonical sentence nếu core meaning và label giữ nguyên. Interpretation thay đổi đủ để label không còn phù hợp thì `rejected` (§§19–21).
- **Invalid/boundary cases:** `+1` duplication thuộc Keyboard; `+3` repetition thuộc Elongation theo benchmark convention. Already elongated token, non-alphabetic token, respelling, stripping, shortening, symbol/separator insertion hoặc whitespace change không hợp lệ cho controlled Elongation (§§12–18, 31–32).

Một occurrence tạo một deterministic +3 preview. Các ví dụ cơ chế ngoài approved list không tự trở thành targets.

### 7.6 Spacing Manipulation

Nguồn: [spacing.md](rules/spacing.md), §§1.1–31, 41–46, 49, 51.

**SPLIT**

- Match approved canonical target ở resource version đã chốt; frozen v1 trong §§1.1, 49 chỉ gồm `chó`, `xác`, `ngu`. Không SPLIT mọi token có internal boundary.
- Chèn **đúng một whitespace** tại một internal alphabetic/grapheme boundary của một token. Không phá Vietnamese grapheme/combining representation; giữ nguyên tất cả lexical characters và case (§§3–7).
- Review từng candidate split point trong context: token còn nhận ra, sentence reasonably readable, meaning và label giữ, không ambiguity quá mức (§6). Approval của target không tự duyệt tất cả split points.
- Các alternatives như `ngu → n gu / ng u` được review thành rows riêng cùng position. Multi-space form như `n g u`, dù có observed evidence, không phải one-operation Part 1 variant (§§5, 8, 42.3).
- Output làm từ gốc không còn dễ nhận ra bị reject theo §42.2; các trường hợp chưa chắc readability/meaning ghi `uncertain` theo §§6, 16, 45.

**MERGE**

- Canonical span phải thực sự tồn tại trong câu và thuộc **approved multi-token cohesive span** list. Frozen v1 chỉ có `1 tháng`, `chia tay`, `con chó`; rejected `mà tui` không được dùng (§§1.1, 12–13).
- Chỉ xóa internal whitespace của đúng approved span; giữ toàn bộ lexical characters, diacritics, case và các phần khác của câu. Không arbitrary merge adjacent words hoặc bỏ mọi whitespace (§§9–13, 19, 42.1).
- Lexical components vẫn nhận diện được, sentence reasonably readable, intended meaning và label giữ nguyên (§13). Span-level approval không thay occurrence-level validation.
- Dùng thuật ngữ approved cohesive span; không coi mọi span là “từ ghép” (§11). Ví dụ `mọi người`, `hôm nay`, `đi học` minh họa cơ chế, không thuộc frozen MERGE v1 chỉ vì xuất hiện trong phần ví dụ.
- Theo §51, gap phải non-empty whitespace-only, không vượt punctuation/emoji. Atypical input spacing cần canonical/context review; không tự collapse hoặc sửa immutable text.

**Chung cho Spacing**

- Whitespace-only transformation; không đồng thời bỏ dấu, thêm/xóa lexical character, repeat, respell hoặc abbreviate (§19). Không thay punctuation spacing; không automatic SPLIT/MERGE URL, mention, hashtag, emoji hoặc special placeholder; không perturb trực tiếp already non-standard spacing (§§26–28, 41).
- Output không cần chuẩn hay hoàn toàn tự nhiên như canonical, nhưng reasonably interpretable, nhận ra expression mà không phải đoán quá mức (§16). Không áp độ tự nhiên của Elongation sang Spacing.
- Không đổi lexical content, target/polarity, thêm meaning, xóa harmful cue hoặc tạo interpretation khác đáng kể. Nếu khó hiểu đến mức label không chắc chắn thì `rejected` (§§17–18).
- Whitespace-only insertion/removal thuộc Spacing; non-whitespace separator thuộc Obfuscation. Shortening, respelling, stripping, repetition thuộc mechanism tương ứng. Mixed example `mọi người → moinguoi` không phải pure Spacing (§§20–25, 42–43).
- Mỗi generated sentence chỉ một SPLIT hoặc một MERGE operation, không combine. Review tất cả candidates trong clean set trước selection; SPLIT alternatives cùng token không tạo nhiều physical positions. Part 1 chọn một physical position ở cấp `spacing_manipulation`, không chọn riêng một position cho mỗi subtype (§§29–31, 49).

## 8. Common Review Questions

Giang và Tín dùng cùng thứ tự sau, trả lời dựa trên checklist đúng phenomenon:

1. Transformation có đúng phenomenon, subtype và transformation unit không?
2. Variant có đúng operational rule và mapping/approved target/span/resource version đã chốt không?
3. Canonical expression/intended lexical meaning có còn nhận diện được trong generated sentence không?
4. Intended meaning, target/polarity và relevant harmful cues có được giữ theo rulebook không?
5. Generated sentence có còn phù hợp với ground-truth label không?
6. Context có hỗ trợ interpretation không; các điều kiện riêng về ambiguity/readability/naturalness có đạt không?
7. Có thêm unintended mechanism, taxonomy conflict hoặc double-count với phenomenon khác không?

Nguồn cho câu hỏi: các sections dẫn ở §6 và checklists §7. Câu 6 không đặt lexical uniqueness cho Missing Diacritics, không đặt naturalness chung cho mọi phenomenon, không dùng độ khó đọc để phân Teencode/Abbreviation.

Sau đó ghi một trong ba decisions và reason cho occurrence. Reference mismatch là lỗi lineage cần ghi nhận, không phải lý do tự sửa reference hay thêm decision class.

## 9. Independent Review Procedure

Workflow bắt buộc:

```text
Clean review set (coverage/resource version đã chốt; editable fields trống)
→ Copy Giang + Copy Tín từ cùng clean set
→ Giang và Tín review độc lập toàn bộ cùng tập items
→ Không xem decisions/reasons của nhau
→ Chỉ điền bốn reviewer-editable fields
→ Hoàn thành toàn bộ hai bản
→ Đối chiếu reference/schema/IDs với clean set
→ Compare decisions và reconciliation
```

Hai bản phải có cùng review IDs và immutable references. Không copy reviewer decisions hoặc tự kế thừa approval từ target/mapping-level review. Đọc canonical và generated sentence cho từng item, dùng §§7–8; giữ uncertainty thay vì tự giải quyết methodology gap.

Không sửa/xóa reference rows, đổi label, thêm variant hoặc thay resource trong lúc review. Nếu reference lỗi, ghi reason để kiểm tra; finalization phải chờ reference integrity được xác nhận. Clean set và hai independent reviews được giữ làm evidence, không ghi đè bằng joint decisions.

## 10. Reconciliation

Chỉ compare sau khi cả hai đã hoàn thành toàn bộ review và reference/schema/ID integrity được xác nhận.

| Giang vs. Tín | Reconciliation outcome |
| --- | --- |
| Cùng một decision | Consensus: giữ decision đó và cả hai reasons làm evidence. |
| Khác decision | Disagreement: giữ nguyên hai decisions/reasons, đưa item vào reconciliation để thảo luận. |

Consensus có thể là `eligible`, `uncertain` hoặc `rejected`. Cùng `uncertain` không được đổi thành approval. Reference mismatch, missing/invalid decision hoặc missing item phải được xử lý trước khi công nhận review hoàn tất; không diễn giải ô trống thành decision.

Không ưu tiên Giang hoặc Tín, không tự lấy `eligible` khi chỉ một người approve, không lấy model output làm tie-breaker. Reconciliation status chỉ mô tả workflow, không tạo decision class mới.

## 11. Joint Adjudication

Disagreement cần quyết định chung của Giang và Tín, dựa trên **rulebook đúng phenomenon + canonical/generated context**. Đọc lại rule/subtype, constraint và hai reasons; không sửa independent reviews để làm chúng có vẻ đồng thuận.

Ghi riêng các fields:

```text
final_decision
final_reason
adjudicators
adjudication_date
```

`final_decision` vẫn chỉ là `eligible`, `uncertain`, `rejected`. `final_reason` nêu căn cứ rulebook và nhận xét contextual; `adjudicators` ghi Giang và Tín, `adjudication_date` ghi ngày quyết định chung thực sự được thực hiện.

M9E adjudication dùng `final_adjudicated_decision` / `final_adjudicated_reason`, sau finalization chuyển thành `final_decision` / `final_reason`; protocol dùng tên final chung ở trên với cùng semantics. Giữ review ID, hai independent decisions/reasons và reference để trace quyết định cuối.

Không tự điền final decision khi adjudication chưa hoàn thành. Nếu cùng xác nhận vẫn chưa chắc, ghi final `uncertain` và lý do; không buộc chuyển thành `eligible`. Nếu rulebook chưa đủ để quyết định, ghi vấn đề vào §14 để Giang review, không tự sửa methodology.

## 12. Final Human-Validated Set

Finalization chỉ tổng hợp **explicit consensus** hoặc **completed joint adjudication**, sau khi kiểm reference integrity và review completeness. Consensus chuyển decision đã thống nhất thành `final_decision`; provenance giữ cả hai reviewer reasons. Disagreement dùng quyết định joint đã ghi đầy đủ ở §11.

Chỉ rows có **`final_decision = eligible`** mới vào Final Human-Validated eligible set. Final `uncertain`, `rejected` và rows chưa có final decision không được đưa vào builder như Human-Approved rows. Giữ chúng trong review evidence để trace, không xóa hay biến target approval thành occurrence approval.

Sau đó mới thực hiện:

```text
Final Human-Validated rows
→ Generic C3 Part 1 Builder
→ Stable Hash part1-v1
→ Selected Part 1 position/variants
```

**Stable Hash KHÔNG được dùng trước Human Review.** Không hash-prefilter review items, không giới hạn clean set còn một position và không cho reviewer xem selected position/hash result.

Builder chọn đúng một eligible physical position cho mỗi `(source_id, phenomenon)`, sau đó giữ các Human-Approved valid variants tại position đó. Với Keyboard và Spacing, selection không tách theo subtype; nhiều subtype/alternative rows cùng span vẫn là một physical position. Mỗi emitted sentence chỉ dùng một operation/subtype.

Phần selection tuân theo [Master Pipeline, Stage J](master_pipeline.md#16-stage-j--part-1-single-position-robustness); linguistic eligibility và variants vẫn theo đúng sáu rulebooks. Protocol không bổ sung selection algorithm, fallback rule, Severity design hoặc resource expansion.

### TC/ABB v8 opt-in — giữ riêng contextual và operational decisions

Đối với TC/ABB v8 opt-in, Final Human-Validated Set giữ nguyên Stage J `final_decision`, reviewer provenance và exact occurrence. Sau contextual review, adapter xác minh independent mapping authority và áp same-phenomenon arbitration. Independent eligible component được ưu tiên trước phrase. Các phrase còn lại được xét theo độ dài giảm dần rồi `(start_char,end_char,position_id)` tăng dần. Mọi distinct approved variants cùng parent được giữ, với suppression reasons và winner IDs ở operational audit riêng.

Freeze final operational eligible pool từ các occurrences Stage J eligible và arbitration KEEP, rồi truyền pool đã freeze vào unchanged `part1-v1` builder. E, pool hashes, selected span và source exclusions được báo cáo riêng. E=0 được ghi nhận trước selection. Xem [Controlled Perturbation Generation Protocol](master_pipeline.md#controlled-perturbation-generation-protocol) để đối chiếu thứ tự G02 và witness. Nguồn addendum SHA-256 `e4a71fffc5a21e1cf781d55f24e5215e3708e483e76c466cf01d85fbc1206dca`. Việc nối official Stage J và freeze dataset còn cần verification và authority riêng.

## 13. Prohibited Information During Review

Reviewer không được dùng các thông tin sau để quyết định, lọc hoặc ưu tiên items:

- PhoBERT prediction.
- ViSoBERT prediction.
- XLM-R prediction.
- Model confidence.
- Model error/failure information.
- Prediction Flip Rate.
- Robustness Drop.
- Stable Hash result.
- Severity level.

Human Review phải **model-independent**. Clean reviewer-facing set không chứa các thông tin bị cấm; reconciliation/joint adjudication cũng không dùng chúng. Quyết định dựa trên frozen rule/resource và contextual linguistic validity, meaning, label. Không chạy inference hoặc dùng expected model difficulty để lựa chọn occurrence.

## 14. Open Issues / Rulebook Gaps

Các điểm dưới đây được ghi nhận từ rulebooks hiện tại để Giang review; protocol không tự giải quyết hoặc sửa frozen rules.

| Issue | Nguồn | Điều chưa đủ cụ thể / cần giữ nguyên |
| --- | --- | --- |
| Tiêu chí định tính về context/interpretability/naturalness | Teencode §§8, 11.6, 12; Abbreviation §§9–10, 13; Missing Diacritics §§6–8, 20; Keyboard §§11, 28; Elongation §§6.2, 23; Spacing §§6, 16 | Các cụm “đủ rõ”, “reasonably understandable”, “tương đối tự nhiên”, “ambiguity quá mức” chưa có rubric/threshold chung. Không tự đặt readability score, frequency cutoff hoặc mức naturalness mới. Ghi reason theo từng occurrence; giữ các khác biệt đã chốt giữa phenomena. |
| Ranh giới `uncertain` và `rejected` ở một số ambiguous cases | Abbreviation §§10, 12.7; Missing Diacritics §§7–8, 20, 28.8; Keyboard §§11, 28; Elongation §23; Spacing §§6, 16, 45 | Nguồn cho phép `uncertain / reject` nhưng chưa chỉ định một cutoff thống nhất. Không tự thay bằng policy “mọi ambiguity đều reject” hay “mọi ambiguity đều uncertain”. Các trường hợp có rule reject rõ về label/constraint vẫn theo rule đó; uncertainty chưa giải quyết không vào eligible set. |
| Case policy cho KEY_IME ALL-CAPS / unusual mixed case | Keyboard §57 | Rule yêu cầu deterministic case policy, đưa ví dụ uppercase có thể freeze, cho phép human review hoặc loại nếu ambiguous; chưa quy định một reviewer cutoff cho mọi unusual case. Đối chiếu version/policy đã chốt của đợt review; không sáng tạo thêm case variant hoặc sửa canonical input. |
| Atypical canonical spacing trong MERGE occurrences | Spacing §51 và §§13, 41 | Stage A cho whitespace-only gaps và yêu cầu canonical/context Human Review khi spacing atypical; chưa nêu ranh giới chi tiết giữa atypical gap chấp nhận được và canonical-input issue. Không tự collapse spacing hoặc coi mọi technical match là eligible. |

Hai điểm dễ nhầm đã có quyết định rõ trong nguồn, **không phải gap cần tự sửa**: Missing Diacritics không yêu cầu duy nhất một lexical interpretation (§7); Elongation cho phép expressive emphasis nếu core meaning và label giữ (§20). Frozen target/span restrictions của Elongation và Spacing cũng đã rõ; ví dụ ngoài lists không phải authorization mở rộng resource.

Nếu đợt review sau gặp inconsistency hoặc case mà rulebook không đủ support, giữ reference, ghi rõ source/section và vấn đề trong reason để Giang xem xét. Không giải quyết bằng model output, resource expansion, sửa rulebook hoặc thay đổi taxonomy trong protocol này.
