/** Export the validated M9E comparison JSON as an empty-decision XLSX. */

import fs from 'node:fs/promises';
import path from 'node:path';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const root = process.cwd();
const input = path.join(root, 'tmp', 'm9e_adjudication_build_input.json');
const output = path.join(root, 'data', 'interim', 'obfuscation_v2_m9e',
  'm9e_adjudication_comparison.xlsx');
const previewDir = path.join(root, 'tmp', 'm9e_adjudication_build');
const data = JSON.parse(await fs.readFile(input, 'utf8'));
await fs.mkdir(previewDir, { recursive: true });
try {
  await fs.access(output);
  throw new Error(`Refusing to overwrite existing adjudication workbook: ${output}`);
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}

const widths = {
  Summary: [25, 19, 35, 21, 39, 19, 68],
  'QA Issues': [29, 34, 20, 32, 56, 56, 56, 15, 68],
  'Rule Excluded': [19, 18, 24, 21, 17, 20, 30, 68, 68, 19, 55, 19, 55, 33, 36],
  'Lexical Adjudication': [21, 17, 20, 30, 21, 18, 25, 19, 58, 19, 58,
    30, 30, 58, 25, 22, 58],
  'Contextual Adjudication': [19, 25, 21, 17, 20, 29, 13, 22, 24, 16,
    16, 26, 21, 72, 72, 19, 58, 19, 58, 31, 30, 58, 25, 22, 58],
  'In-Scope Consensus': [19, 19, 25, 17, 20, 30, 20, 20, 24],
};
const reviewerColumns = {
  'Rule Excluded': { giang: [9, 10], tin: [11, 12] },
  'Lexical Adjudication': { giang: [7, 8], tin: [9, 10] },
  'Contextual Adjudication': { giang: [15, 16], tin: [17, 18] },
  'In-Scope Consensus': { giang: [6, 6], tin: [7, 7] },
};
const finalColumns = {
  'Lexical Adjudication': [12, 16],
  'Contextual Adjudication': [20, 24],
};

function col(index) {
  let n = index + 1;
  let result = '';
  while (n > 0) {
    n--;
    result = String.fromCharCode(65 + n % 26) + result;
    n = Math.floor(n / 26);
  }
  return result;
}

const workbook = Workbook.create();
for (const block of data.sheets) {
  const sheet = workbook.worksheets.add(block.name);
  const lastCol = col(block.headers.length - 1);
  const lastRow = block.rows.length + 1;
  const full = sheet.getRange(`A1:${lastCol}${lastRow}`);
  full.values = [block.headers, ...block.rows];
  full.format.font.name = 'Arial';
  full.format.font.size = 10;
  full.format.wrapText = true;
  full.format.rowHeight = ['Rule Excluded', 'Contextual Adjudication'].includes(block.name) ? 68 : 38;
  sheet.showGridLines = false;
  sheet.freezePanes.freezeRows(1);
  const header = sheet.getRange(`A1:${lastCol}1`);
  header.format.fill = '#17365D';
  header.format.font.color = '#FFFFFF';
  header.format.font.bold = true;
  header.format.rowHeight = 46;
  widths[block.name].forEach((width, index) => {
    sheet.getRange(`${col(index)}:${col(index)}`).format.columnWidth = width;
  });

  if (reviewerColumns[block.name] && block.rows.length) {
    const { giang, tin } = reviewerColumns[block.name];
    sheet.getRange(`${col(giang[0])}2:${col(giang[1])}${lastRow}`).format.fill = '#E8F1FA';
    sheet.getRange(`${col(tin[0])}2:${col(tin[1])}${lastRow}`).format.fill = '#EEEAF6';
  }
  if (finalColumns[block.name] && block.rows.length) {
    const [first, last] = finalColumns[block.name];
    sheet.getRange(`${col(first)}2:${col(last)}${lastRow}`).format.fill = '#FFF0C2';
    sheet.getRange(`${col(first)}1:${col(last)}1`).format.fill = '#8C5C12';
    sheet.getRange(`${col(first)}2:${col(first)}${lastRow}`).dataValidation = {
      rule: { type: 'list', values: ['eligible', 'uncertain', 'rejected'] },
    };
  }
  if (block.name === 'Rule Excluded' && block.rows.length) {
    sheet.getRange(`N2:O${lastRow}`).format.fill = '#E4E4E4';
  }
  if (block.rows.length > 0) {
    sheet.tables.add(`A1:${lastCol}${lastRow}`, true,
      block.name.replace(/[^A-Za-z]/g, '') + 'M9E');
  }
}

workbook.recalculate();
for (const [name, range] of [
  ['Summary', 'A1:G12'],
  ['Rule Excluded', 'A1:I5'],
  ['Lexical Adjudication', 'A1:L5'],
  ['Contextual Adjudication', 'M1:Y4'],
]) {
  const image = await workbook.render({ sheetName: name, range, scale: 1, format: 'png' });
  await fs.writeFile(path.join(previewDir, `${name.replaceAll(' ', '_')}.png`),
    Buffer.from(await image.arrayBuffer()));
}
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(output);
console.log(JSON.stringify({ output,
  sheets: data.sheets.map(sheet => [sheet.name, sheet.rows.length]) }));
