import {
  createHash,
} from 'node:crypto';
import {
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { basename, extname, join } from 'node:path';

const MAX_BYTES = 10 * 1024 * 1024;
const ALLOWED = new Set([
  '.pdf', '.doc', '.docx', '.ppt', '.pptx', '.txt', '.md', '.csv',
  '.png', '.jpg', '.jpeg', '.webp', '.py', '.mjs', '.js', '.ts',
  '.c', '.h', '.cpp', '.java', '.json', '.yaml', '.yml',
]);
const DENIED = new Set([
  '.exe', '.msi', '.bat', '.cmd', '.ps1', '.com', '.scr', '.lnk',
  '.html', '.htm', '.svg', '.js.map', '.jar',
]);

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function safeFilename(value) {
  const raw = basename(String(value || 'material.bin'));
  const extension = extname(raw).toLowerCase();
  const stem = raw.slice(0, raw.length - extension.length)
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    .replace(/[. ]+$/g, '')
    .slice(0, 160) || 'material';
  return { filename: `${stem}${extension}`, extension };
}

function mimeFor(extension) {
  return {
    '.pdf': 'application/pdf',
    '.doc': 'application/msword',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.ppt': 'application/vnd.ms-powerpoint',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.txt': 'text/plain',
    '.md': 'text/markdown',
    '.csv': 'text/csv',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.py': 'text/x-python',
    '.js': 'text/javascript',
    '.mjs': 'text/javascript',
    '.ts': 'text/typescript',
    '.c': 'text/x-c',
    '.h': 'text/x-c',
    '.cpp': 'text/x-c++',
    '.java': 'text/x-java',
    '.json': 'application/json',
    '.yaml': 'application/yaml',
    '.yml': 'application/yaml',
  }[extension] || 'application/octet-stream';
}

function sniffMatches(buffer, extension) {
  const head = buffer.subarray(0, 16);
  if (extension === '.pdf') return head.subarray(0, 5).toString('ascii') === '%PDF-';
  if (['.docx', '.pptx'].includes(extension)) {
    return head[0] === 0x50 && head[1] === 0x4b;
  }
  if (extension === '.doc' || extension === '.ppt') {
    return head[0] === 0xd0 && head[1] === 0xcf && head[2] === 0x11 && head[3] === 0xe0;
  }
  if (extension === '.png') {
    return head.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]));
  }
  if (['.jpg', '.jpeg'].includes(extension)) {
    return head[0] === 0xff && head[1] === 0xd8;
  }
  if (extension === '.webp') {
    return head.subarray(0, 4).toString('ascii') === 'RIFF'
      && head.subarray(8, 12).toString('ascii') === 'WEBP';
  }
  return true;
}

export function ingestLearningMaterial({
  root,
  source,
  sender_ref,
  event_id,
  message_id,
  attachment_id,
  original_filename,
  accompanying_text = '',
  source_conversation = '',
  transport_receipt_ref = '',
  content_base64,
}) {
  const { filename, extension } = safeFilename(original_filename);
  if (DENIED.has(extension) || !ALLOWED.has(extension)) {
    return { ok: false, code: 'UNSUPPORTED_FILE_TYPE', error: `unsupported file type: ${extension || 'none'}` };
  }
  if (!content_base64 || typeof content_base64 !== 'string') {
    return { ok: false, code: 'VALIDATION_ERROR', error: 'content_base64 is required' };
  }
  let buffer;
  try {
    buffer = Buffer.from(content_base64, 'base64');
  } catch {
    return { ok: false, code: 'VALIDATION_ERROR', error: 'content_base64 is invalid' };
  }
  if (!buffer.length || buffer.length > MAX_BYTES) {
    return { ok: false, code: 'FILE_TOO_LARGE', error: `file must be 1-${MAX_BYTES} bytes` };
  }
  if (!sniffMatches(buffer, extension)) {
    return { ok: false, code: 'MIME_MISMATCH', error: 'file contents do not match the extension' };
  }
  const digest = sha256(buffer);
  const stable = `${source || 'external'}:${event_id || message_id || ''}:${attachment_id || filename}:${digest}`;
  const id = `lm_${createHash('sha256').update(stable).digest('hex').slice(0, 16)}`;
  const ref = `cairn:learning-material:${id}`;
  const folder = join(root, id);
  const manifestPath = join(folder, 'manifest.json');
  if (existsSync(manifestPath)) {
    return { ok: true, deduplicated: true, material: JSON.parse(readFileSync(manifestPath, 'utf8')) };
  }
  const staging = `${folder}.tmp-${process.pid}`;
  mkdirSync(staging, { recursive: true });
  const stored = join(staging, filename);
  const material = {
    schema: 'cairn.learning-material.v1',
    id,
    cairn_ref: ref,
    owner: 'CAIRN',
    source: String(source || 'external'),
    sender_ref: String(sender_ref || ''),
    event_id: String(event_id || ''),
    message_id: String(message_id || ''),
    attachment_id: String(attachment_id || ''),
    original_filename: filename,
    media_type: mimeFor(extension),
    size_bytes: buffer.length,
    content_sha256: digest,
    accompanying_text: String(accompanying_text || '').slice(0, 12000),
    source_conversation: String(source_conversation || '').slice(0, 240),
    transport_receipt_ref: String(transport_receipt_ref || '').slice(0, 240),
    received_at: new Date().toISOString(),
    retrieval_state: 'RETRIEVED',
    inspection_state: 'RETRIEVED',
    inspected: false,
    original_path: stored,
    executable: false,
  };
  writeFileSync(stored, buffer);
  writeFileSync(join(staging, 'manifest.json'), JSON.stringify(material, null, 2), 'utf8');
  try {
    renameSync(staging, folder);
  } catch (error) {
    try { rmSync(staging, { recursive: true, force: true }); } catch { /* best effort */ }
    if (existsSync(manifestPath)) {
      return { ok: true, deduplicated: true, material: JSON.parse(readFileSync(manifestPath, 'utf8')) };
    }
    throw error;
  }
  return { ok: true, deduplicated: false, material };
}
