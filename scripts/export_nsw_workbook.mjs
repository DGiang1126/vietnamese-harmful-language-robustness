// Workbook companion for export_nsw_dictionary.py; uses the bundled Artifact Tool.
import fs from 'node:fs/promises';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const [payloadPath, outputPath, previewDir] = process.argv.slice(2);
const { mapping, columns, quick_columns, quick_headers, metadata } = JSON.parse(await fs.readFile(payloadPath, 'utf8'));
const wb = Workbook.create();
const quick = wb.worksheets.add('Quick Review');
const full = wb.worksheets.add('Full Mapping');
const readme = wb.worksheets.add('Read Me');
const letter = n => String.fromCharCode(65 + n);
const literal = value => typeof value === 'string' && value.startsWith('=') ? "'" + value : value;

function dataSheet(sheet, fields, widths, tableName, headers = fields) {
  const last = letter(fields.length - 1), bottom = mapping.length + 1;
  sheet.getRange(`A1:${last}${bottom}`).values = [headers, ...mapping.map(r => fields.map(k => literal(r[k])))];
  sheet.showGridLines = false;
  sheet.getRange(`A1:${last}${bottom}`).format.font = { name: 'Arial', size: 10, color: '#202B3A' };
  sheet.getRange(`A1:${last}${bottom}`).format.verticalAlignment = 'center';
  sheet.getRange(`A1:${last}${bottom}`).format.wrapText = true;
  sheet.getRange(`A1:${last}1`).format = { fill: '#233B53', font: { name: 'Arial', size: 10, bold: true, color: '#FFFFFF' }, rowHeight: 48, horizontalAlignment: 'center', verticalAlignment: 'center', wrapText: true };
  fields.forEach((key, i) => {
    sheet.getRange(`${letter(i)}1:${letter(i)}${bottom}`).format.columnWidth = widths[i];
    if (typeof mapping[0][key] === 'number') sheet.getRange(`${letter(i)}2:${letter(i)}${bottom}`).setNumberFormat('#,##0');
  });
  sheet.getRange(`A2:${last}${bottom}`).format.autofitRows();
  sheet.freezePanes.freezeRows(1);
  sheet.tables.add(`A1:${last}${bottom}`, true, tableName);
}
dataSheet(quick, quick_columns, [18, 24, 16, 16, 16, 18, 20, 88], 'QuickReviewData', quick_headers);
dataSheet(full, columns, [18, 24, 18, 52, 18, 18, 18, 18, 20, 18, 20, 88, 18, 42], 'FullMappingData');
quick.tabColor = '#233B53';
readme.tabColor = '#7E8C99';
readme.showGridLines = false;
const notes = [
  ['Vietnamese NSW Dictionary — M10C', ''],
  ['Phạm vi', 'Lookup trên toàn bộ 6.680 Original ViHSD Test Raw sentences. Không chạy normalization inference.'],
  ['Nguồn từ điển', metadata.resource.source_url],
  ['Commit', metadata.resource.pinned_commit],
  ['SHA-256', metadata.resource.sha256],
  ['Nguồn gốc', 'DERIVED FROM VILEXNORM. Không phải nguồn annotation độc lập.'],
  ['Trạng thái', 'needs_review. Candidate chỉ là bằng chứng tra cứu, không phải Human-Verified Gold.'],
  ['Cách đọc', 'Quick Review chứa các cột chính. Full Mapping giữ đủ cột như CSV. Mỗi dòng là một cặp key/candidate phân biệt.'],
  ['variant_core / canonical_core', 'Giữ nguyên chuỗi key/candidate công bố, kể cả khoảng trắng cuối và cách mã hóa Unicode. Không tự gộp các chuỗi nhìn giống nhau.'],
  ['all_candidates_json', 'Giữ tất cả candidates theo thứ tự nguồn. Không chọn nghĩa đầu tiên và không tự sửa câu.'],
  ['Đếm xuất hiện', 'Source/position counts đếm key khớp, không xác nhận candidate đúng. Counts lặp lại cho các candidates của cùng key; không cộng các dòng để tính corpus coverage.'],
  ['Unicode và phrase', 'NFC chỉ ở bản tìm kiếm phụ; Raw không đổi. Keys được trim khi tìm, phrase cho phép một hoặc nhiều khoảng trắng. Punctuation trong key là literal.'],
  ['Ký hiệu # + =', 'Chỉ khớp token đứng riêng có biên whitespace hoặc đầu/cuối câu; không khớp trong hashtag, biểu thức hay chuỗi ký hiệu dài.'],
  ['Offsets', 'start_char/end_char là khoảng [start, end), tính từ 0 trên chuỗi Raw gốc. Giữ các lần lặp và overlap.'],
  ['Nhãn', '0 = CLEAN; 1 = OFFENSIVE; 2 = HATE. Các nhãn gốc không đổi.'],
  ['Số keys / candidate mappings', `${metadata.resource.key_count} / ${metadata.resource.candidate_mapping_count}`],
  ['Câu có hit / không có hit', `${metadata.coverage.matched_sentences} / ${metadata.coverage.unmatched_sentences}`],
  ['Relevant mapping pairs', mapping.length],
  ['WPS / Excel', 'XLSX chuẩn, Unicode, filter và frozen header. Không macro hoặc công thức thực thi trong dữ liệu.'],
];
readme.getRange(`A1:B${notes.length}`).values = notes;
readme.getRange(`A1:B${notes.length}`).format.font = { name: 'Arial', size: 10, color: '#202B3A' };
readme.getRange(`A1:B${notes.length}`).format.wrapText = true;
readme.getRange(`A1:B${notes.length}`).format.verticalAlignment = 'center';
readme.getRange(`A1:A${notes.length}`).format.columnWidth = 37;
readme.getRange(`B1:B${notes.length}`).format.columnWidth = 120;
readme.getRange('A1').format.font = { name: 'Arial', size: 14, bold: true, color: '#233B53' };
readme.getRange(`A2:A${notes.length}`).format.font.bold = true;
readme.getRange(`A1:B${notes.length}`).format.autofitRows();
wb.recalculate();
console.log((await wb.inspect({ kind: 'table', range: "'Quick Review'!A1:G3", include: 'values,formulas', tableMaxRows: 3, tableMaxCols: 7, maxChars: 1800 })).ndjson);
console.log((await wb.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!', options: { useRegex: true, maxResults: 10 }, maxChars: 1000 })).ndjson);
for (const [sheetName, range, name] of [
  ['Quick Review', 'A1:H8', 'quick-review'],
  ['Full Mapping', 'A1:G6', 'full-mapping'],
  ['Read Me', `A1:B${notes.length}`, 'read-me'],
]) {
  const image = await wb.render({ sheetName, range, scale: 1, format: 'png' });
  await fs.writeFile(`${previewDir}/${name}.png`, new Uint8Array(await image.arrayBuffer()));
}
const output = await SpreadsheetFile.exportXlsx(wb);
await output.save(outputPath);
console.log('Workbook exported with three sheets');
