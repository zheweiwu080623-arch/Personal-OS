import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ingestLearningMaterial } from '../lib/learning-material-intake.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (!condition) failures += 1;
  console.log(`${condition ? 'PASS' : 'FAIL'} ${label}${!condition && detail ? ` -- ${detail}` : ''}`);
};

const root = mkdtempSync(join(process.env.PLANNER_TEST_TMP || tmpdir(), 'learning-intake-'));
try {
  const pdf = Buffer.from('%PDF-1.7\nTOEFL speaking material\n');
  const base = {
    root,
    source: 'qq_official',
    sender_ref: 'owner-openid',
    event_id: 'event-1',
    message_id: 'message-1',
    attachment_id: 'attachment-1',
    original_filename: 'TOEFL Speaking.pdf',
    accompanying_text: '放入 TOEFL Speaking',
    content_base64: pdf.toString('base64'),
  };
  const first = ingestLearningMaterial(base);
  const second = ingestLearningMaterial(base);
  ok('supported attachment is stored with a stable Cairn ref',
    first.ok && first.material.cairn_ref.startsWith('cairn:learning-material:')); 
  ok('same event and attachment are deduplicated',
    second.ok && second.deduplicated && second.material.cairn_ref === first.material.cairn_ref);
  const mismatch = ingestLearningMaterial({
    ...base,
    attachment_id: 'attachment-2',
    content_base64: Buffer.from('not a pdf').toString('base64'),
  });
  ok('extension/content mismatch is rejected', !mismatch.ok && mismatch.code === 'MIME_MISMATCH');
  const executable = ingestLearningMaterial({
    ...base,
    original_filename: 'malware.exe',
    attachment_id: 'attachment-3',
  });
  ok('executable extension is rejected', !executable.ok && executable.code === 'UNSUPPORTED_FILE_TYPE');
} finally {
  try { rmSync(root, { recursive: true, force: true }); } catch { /* temp cleanup */ }
}

console.log(failures ? `learning-material-intake.test: FAIL (${failures})` : 'learning-material-intake.test: PASS');
process.exit(failures ? 1 : 0);
