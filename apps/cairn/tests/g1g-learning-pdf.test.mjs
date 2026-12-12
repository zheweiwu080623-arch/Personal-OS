import { spawnSync } from 'node:child_process';
import {
  existsSync,
  mkdtempSync,
  readFileSync,
  rmSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { publishHandbookPdf } from '../lib/learning-pdf.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (!condition) failures += 1;
  console.log(`${condition ? 'PASS' : 'FAIL'} ${label}${!condition && detail ? ` -- ${detail}` : ''}`);
};

const root = mkdtempSync(join(process.env.PLANNER_TEST_TMP || tmpdir(), 'g1g-pdf-'));
try {
  const handbook = {
    id: 'lhb_g1g_pdf_test',
    title: 'TOEFL 中文讲义',
    version: 1,
    markdown: [
      '# TOEFL 中文讲义',
      '',
      '这是一份中文技术学习讲义。',
      '',
      '## 数学公式',
      '',
      '行内公式 $a^2+b^2=c^2$。',
      '',
      '$$\\begin{aligned}x&=a+b\\\\y&=c+d\\end{aligned}$$',
      '',
      '$$\\begin{bmatrix}1&2\\\\3&4\\end{bmatrix}$$',
      '',
      '$$f(x)=\\begin{cases}x^2,&x>0\\\\0,&x\\le0\\end{cases}$$',
      '',
      '## 表格',
      '',
      '| 项目 | 值 |',
      '| --- | --- |',
      '| 中文 | 可读 |',
      '| 公式 | $QK^T/\\sqrt{d_k}$ |',
      '',
      '## 代码',
      '',
      '```python',
      'price = "$5"',
      'latex = "\\\\frac{1}{2}"',
      '```',
      '',
      '[source: cairn:learning-source:test]',
    ].join('\n'),
  };
  const result = await publishHandbookPdf({
    handbook,
    project: { title: '英语与 TOEFL' },
    projectKey: 'TOEFL',
    exportRoot: join(root, 'Learning Exports'),
  });
  ok('versioned PDF and latest.pdf were created',
    existsSync(result.path) && existsSync(result.latest_path));
  const bytes = readFileSync(result.path);
  ok('published file is a non-trivial PDF',
    bytes.subarray(0, 5).toString('ascii') === '%PDF-' && bytes.length > 10000,
    String(bytes.length));
  const python = process.env.UNIVERSITY_OS_PYTHON || 'python';
  const inspectCode = 'import json,re,sys;from pypdf import PdfReader;'
    + 'reader=PdfReader(sys.argv[1]);'
    + 'text="\\n".join((page.extract_text() or "") for page in reader.pages);'
    + 'print(json.dumps({"pages":len(reader.pages),"chars":len(text),'
    + '"chinese":len(re.findall(r"[\\u4e00-\\u9fff]",text)),'
    + '"source":("[source:" in text),"rawDisplay":("$$" in text)},ensure_ascii=False))';
  const inspect = spawnSync(python, ['-c', inspectCode, result.path], {
    encoding: 'utf8',
    windowsHide: true,
  });
  const proof = JSON.parse(String(inspect.stdout || '{}'));
  ok('real PDF extraction keeps Chinese, source reference and safe LaTeX output',
    proof.pages >= 1 && proof.chinese > 5 && proof.source === true && proof.rawDisplay === false,
    String(inspect.stdout || inspect.stderr || ''));
} finally {
  try { rmSync(root, { recursive: true, force: true }); } catch { /* temp cleanup */ }
}

console.log(failures ? `g1g-learning-pdf.test: FAIL (${failures})` : 'g1g-learning-pdf.test: PASS');
process.exit(failures ? 1 : 0);
