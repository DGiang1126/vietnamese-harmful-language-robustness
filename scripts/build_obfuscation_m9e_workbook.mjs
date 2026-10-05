/** Build the M9E review template from the validated JSON prepared by the Python script. */

import fs from 'node:fs/promises';
import path from 'node:path';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const root = process.cwd();
const input = path.join(root, 'tmp', 'm9e_review_build_input.json');
const output = path.join(root, 'data', 'interim', 'obfuscation_v2_m9e', 'm9e_contextual_review_template.xlsx');
const previewDir = path.join(root, 'tmp', 'm9e_review_build');
const data = JSON.parse(await fs.readFile(input, 'utf8'));
await fs.mkdir(path.dirname(output), { recursive: true });
await fs.mkdir(previewDir, { recursive: true });
try {
  await fs.access(output);
  throw new Error(`Refusing to overwrite existing workbook: ${output}`);
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}

const workbook = Workbook.create();
const widths = {
  'Lexical Variant Review': [18, 17, 18, 28, 17, 15, 23, 23, 32, 24, 28, 35, 24, 23, 32, 22, 19],
  'Contextual Occurrence Review': [17, 25, 17, 18, 18, 66, 66, 66, 12, 20, 22, 15, 15, 28, 19, 19, 26, 32, 22, 19],
  'Historical Reuse': [18, 17, 18, 28, 23, 24, 35, 23, 29, 34, 58, 26, 31, 22, 19],
  'Source Overview': [15, 25, 12, 66, 66, 24, 24, 27, 30, 28, 28, 30],
  'Review Guide': [28, 115],
};
const editCols = {
  'Lexical Variant Review': [13, 16],
  'Contextual Occurrence Review': [16, 19],
  'Historical Reuse': [11, 14],
};

function excelCol(index) {
  let n = index + 1;
  let result = '';
  while (n > 0) {
    n--;
    result = String.fromCharCode(65 + (n % 26)) + result;
    n = Math.floor(n / 26);
  }
  return result;
}

for (const block of data.sheets) {
  const sheet = workbook.worksheets.add(block.name);
  const lastCol = excelCol(block.headers.length - 1);
  const lastRow = block.rows.length + 1;
  const whole = sheet.getRange(`A1:${lastCol}${lastRow}`);
  whole.values = [block.headers, ...block.rows];
  whole.format.font.name = 'Arial';
  whole.format.font.size = 10;
  whole.format.rowHeight = block.name === 'Review Guide' ? 35 : 34;
  whole.format.wrapText = true;

  sheet.showGridLines = false;
  sheet.freezePanes.freezeRows(1);
  const head = sheet.getRange(`A1:${lastCol}1`);
  head.format.fill = '#17365D';
  head.format.font.color = '#FFFFFF';
  head.format.font.bold = true;
  head.format.rowHeight = 42;

  widths[block.name].forEach((width, index) => {
    sheet.getRange(`${excelCol(index)}:${excelCol(index)}`).format.columnWidth = width;
  });

  if (editCols[block.name]) {
    const [first, last] = editCols[block.name];
    sheet.getRange(`${excelCol(first)}2:${excelCol(last)}${lastRow}`).format.fill = '#FFF0C2';
    sheet.getRange(`${excelCol(first)}1:${excelCol(last)}1`).format.fill = '#8C5C12';
  }
  if (block.name === 'Lexical Variant Review') {
    sheet.getRange(`N2:N${lastRow}`).dataValidation = {
      rule: { type: 'list', values: ['eligible', 'uncertain', 'rejected'] },
    };
  }
  if (block.name === 'Contextual Occurrence Review') {
    sheet.getRange(`Q2:Q${lastRow}`).dataValidation = {
      rule: { type: 'list', values: ['eligible', 'uncertain', 'rejected'] },
    };
  }
  if (block.name === 'Historical Reuse') {
    sheet.getRange(`L2:L${lastRow}`).dataValidation = {
      rule: { type: 'list', values: ['confirm_reuse', 'decline_reuse', 'needs_discussion'] },
    };
  }
  if (block.name !== 'Review Guide') {
    sheet.tables.add(`A1:${lastCol}${lastRow}`, true, block.name.replace(/[^A-Za-z]/g, '') + 'M9E');
  }
}

workbook.recalculate();
for (const block of data.sheets) {
  const sheet = workbook.worksheets.getItem(block.name);
  const lastCol = excelCol(Math.min(block.headers.length - 1, block.name === 'Review Guide' ? 1 : 7));
  const image = await workbook.render({ sheetName: block.name, range: `A1:${lastCol}4`, scale: 1.1, format: 'png' });
  await fs.writeFile(path.join(previewDir, `${block.name.replaceAll(' ', '_')}.png`),
    Buffer.from(await image.arrayBuffer()));
  const result = await workbook.inspect({ kind: 'region', sheetId: sheet.name, range: 'A1:D3', maxChars: 800 });
  if (!result) throw new Error(`Workbook inspection failed for ${block.name}`);
}
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(output);
console.log(JSON.stringify({ output, sheets: data.sheets.map(s => [s.name, s.rows.length]) }));
