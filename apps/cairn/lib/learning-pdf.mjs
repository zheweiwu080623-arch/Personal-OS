import { spawn } from 'node:child_process';
import {
  createHash,
} from 'node:crypto';
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const ROOT = resolve(import.meta.dirname, '..');
const RENDERER = join(ROOT, 'modules', 'learning-hub', 'learning-render.js');
const VENDOR = join(ROOT, 'public', 'vendor');
const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
].filter(Boolean);

function chromePath() {
  const found = CHROME_CANDIDATES.find((path) => existsSync(path));
  if (!found) throw new Error('Chrome or Edge is required for local PDF publication');
  return found;
}

function sha256(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex').toUpperCase();
}

function safeName(value, fallback = 'Learning') {
  const clean = String(value || '')
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, ' ')
    .replace(/\s+/g, '_')
    .replace(/^[. ]+|[. ]+$/g, '')
    .slice(0, 100);
  return clean || fallback;
}

function htmlForHandbook(
  handbook,
  projectTitle = '',
  documentLabel = '学习讲义',
  publisherLabel = '由 Personal OS 本地 Markdown / KaTeX 管线发布',
) {
  const markdown = String(handbook.markdown || '');
  const title = String(handbook.title || 'Learning Handbook');
  const version = Number(handbook.version || 0);
  const payload = JSON.stringify(markdown).replaceAll('<', '\\u003c');
  const rendererUrl = pathToFileURL(RENDERER).href;
  const katexCss = pathToFileURL(join(VENDOR, 'katex', 'katex.min.css')).href;
  const markedJs = pathToFileURL(join(VENDOR, 'marked', 'marked.umd.js')).href;
  const purifyJs = pathToFileURL(join(VENDOR, 'dompurify', 'purify.min.js')).href;
  const katexJs = pathToFileURL(join(VENDOR, 'katex', 'katex.min.js')).href;
  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>${title.replace(/[<>&]/g, '')} v${version}</title>
  <link rel="stylesheet" href="${katexCss}">
  <style>
    @page { size: A4; margin: 16mm 17mm 18mm; }
    * { box-sizing: border-box; }
    html { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
    body {
      margin: 0; color: #171820; background: #fff;
      font-family: "Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", sans-serif;
      font-size: 10.5pt; line-height: 1.72;
    }
    .meta {
      margin: 0 0 10mm; padding: 0 0 4mm; border-bottom: 1px solid #d9dbe1;
      display: grid; gap: 1.5mm; color: #555b68; font-size: 9pt;
    }
    .meta b { color: #171820; font-size: 12pt; }
    article { max-width: 100%; overflow-wrap: anywhere; }
    h1, h2, h3, h4 { color: #13141a; line-height: 1.28; break-after: avoid; }
    h1 { font-size: 24pt; margin: 0 0 8mm; }
    h2 { font-size: 17pt; margin: 8mm 0 3mm; padding-top: 3mm; border-top: 1px solid #d9dbe1; }
    h3 { font-size: 13pt; margin: 6mm 0 2mm; }
    h4 { font-size: 11pt; margin: 4mm 0 2mm; }
    p, ul, ol, blockquote, pre, table { margin: 2.5mm 0; }
    a { color: #9f1730; text-decoration: underline; }
    blockquote { margin-left: 0; padding: 2mm 4mm; border-left: 2px solid #b31d3a; background: #f3f3f5; color: #4b5060; }
    table { width: 100%; border-collapse: collapse; table-layout: auto; }
    th, td { padding: 1.8mm 2.2mm; border: 1px solid #ccd0d7; vertical-align: top; text-align: left; word-break: normal; overflow-wrap: anywhere; hyphens: none; }
    th:first-child, td:first-child { min-width: 23mm; }
    th:nth-child(3), td:nth-child(3) { min-width: 12mm; }
    thead { display: table-header-group; }
    tr, img, pre, blockquote { break-inside: avoid; }
    th { background: #eceef2; }
    pre { padding: 3mm; border-radius: 2mm; background: #f0f1f4; color: #171820; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 8.5pt; }
    code { font-family: "Cascadia Mono", Consolas, monospace; }
    .katex-display { overflow: visible; max-width: 100%; }
    .lr-math-error, .lr-math-fallback { color: #9f1730; white-space: pre-wrap; }
  </style>
</head>
<body>
  <header class="meta">
    <b>${String(documentLabel).replace(/[<>&]/g, '')} · 版本 v${version}</b>
    <span>${String(projectTitle || '').replace(/[<>&]/g, '')}</span>
    <span>${String(publisherLabel).replace(/[<>&]/g, '')}</span>
  </header>
  <article id="learning-pdf-content"></article>
  <script src="${markedJs}"></script>
  <script src="${purifyJs}"></script>
  <script src="${katexJs}"></script>
  <script type="module">
    import { renderLearningMarkdown } from ${JSON.stringify(rendererUrl)};
    const markdown = ${payload};
    document.getElementById('learning-pdf-content').innerHTML = renderLearningMarkdown(markdown);
    document.documentElement.dataset.learningRendered = 'true';
  </script>
</body>
</html>`;
}

async function waitJson(url, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return response.json();
    } catch { /* starting */ }
    await new Promise((done) => setTimeout(done, 120));
  }
  throw new Error('local PDF browser did not start');
}

function cdpClient(url) {
  const socket = new WebSocket(url);
  const pending = new Map();
  let id = 1;
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (!message.id || !pending.has(message.id)) return;
    const item = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) item.reject(new Error(message.error.message));
    else item.resolve(message.result);
  });
  const opened = new Promise((done, fail) => {
    socket.addEventListener('open', done, { once: true });
    socket.addEventListener('error', fail, { once: true });
  });
  const call = (method, params = {}) => new Promise((done, fail) => {
    const requestId = id++;
    pending.set(requestId, { resolve: done, reject: fail });
    socket.send(JSON.stringify({ id: requestId, method, params }));
  });
  return { socket, opened, call };
}

async function renderPdf({
  handbook,
  projectTitle,
  outputPath,
  tempRoot,
  documentLabel,
  publisherLabel,
}) {
  mkdirSync(tempRoot, { recursive: true });
  const htmlPath = join(tempRoot, 'handbook.html');
  const profile = join(tempRoot, 'browser-profile');
  mkdirSync(profile, { recursive: true });
  writeFileSync(
    htmlPath,
    htmlForHandbook(handbook, projectTitle, documentLabel, publisherLabel),
    'utf8',
  );
  const chrome = spawn(chromePath(), [
    '--headless=new',
    '--disable-gpu',
    '--disable-background-networking',
    '--no-first-run',
    '--no-default-browser-check',
    '--allow-file-access-from-files',
    '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${profile}`,
    '--window-size=1280,900',
    pathToFileURL(htmlPath).href,
  ], {
    windowsHide: true,
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  const stderr = [];
  chrome.stderr?.on('data', (chunk) => stderr.push(String(chunk)));
  try {
    const portFile = join(profile, 'DevToolsActivePort');
    let port = 0;
    for (let attempt = 0; attempt < 160; attempt += 1) {
      try {
        port = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (port) break;
      } catch { /* starting */ }
      await new Promise((done) => setTimeout(done, 100));
    }
    if (!port) throw new Error(`PDF browser unavailable: ${stderr.join('').slice(-800)}`);
    const targets = await waitJson(`http://127.0.0.1:${port}/json/list`);
    const target = targets.find((row) => row.type === 'page');
    if (!target) throw new Error('PDF browser page target missing');
    const client = cdpClient(target.webSocketDebuggerUrl);
    await client.opened;
    await client.call('Page.enable');
    await client.call('Runtime.enable');
    const deadline = Date.now() + 15000;
    let rendered = false;
    while (Date.now() < deadline) {
      const value = await client.call('Runtime.evaluate', {
        expression: 'document.documentElement.dataset.learningRendered === "true"',
        returnByValue: true,
      });
      if (value.result?.value === true) {
        rendered = true;
        break;
      }
      await new Promise((done) => setTimeout(done, 150));
    }
    if (!rendered) throw new Error('learning handbook rendering did not complete');
    await client.call('Emulation.setEmulatedMedia', { media: 'print' });
    const pdf = await client.call('Page.printToPDF', {
      printBackground: true,
      paperWidth: 8.27,
      paperHeight: 11.69,
      marginTop: 0.62,
      marginBottom: 0.7,
      marginLeft: 0.66,
      marginRight: 0.66,
      displayHeaderFooter: true,
      headerTemplate: '<div></div>',
      footerTemplate: '<div style="width:100%;font-size:8px;color:#666;text-align:center;">'
        + '<span class="pageNumber"></span> / <span class="totalPages"></span></div>',
    });
    mkdirSync(dirname(outputPath), { recursive: true });
    const staging = `${outputPath}.tmp-${process.pid}`;
    writeFileSync(staging, Buffer.from(pdf.data, 'base64'));
    const bytes = readFileSync(staging);
    if (bytes.length < 1024 || bytes.subarray(0, 5).toString('ascii') !== '%PDF-') {
      throw new Error('generated PDF failed basic validation');
    }
    if (existsSync(outputPath)) {
      const previous = `${outputPath}.previous`;
      if (existsSync(previous)) rmSync(previous, { force: true });
      renameSync(outputPath, previous);
    }
    renameSync(staging, outputPath);
    try { client.socket.close(); } catch { /* closed */ }
    return { path: outputPath, size_bytes: bytes.length, sha256: sha256(outputPath) };
  } finally {
    try { if (!chrome.killed) chrome.kill(); } catch { /* exited */ }
    try { rmSync(tempRoot, { recursive: true, force: true }); } catch { /* temp cleanup */ }
  }
}

export async function publishHandbookPdf({
  handbook,
  project,
  exportRoot,
  projectKey = '',
  documentLabel = '学习讲义',
  publisherLabel = '由 Personal OS 本地 Markdown / KaTeX 管线发布',
}) {
  if (!handbook?.id || !handbook?.markdown) {
    throw new Error('handbook id and markdown are required');
  }
  const folderName = safeName(projectKey || project?.title || 'Learning', 'Learning');
  const title = safeName(handbook.title || 'Handbook', 'Handbook');
  const version = Number(handbook.version || 0);
  const folder = join(exportRoot, folderName);
  mkdirSync(folder, { recursive: true });
  const versionedPath = join(folder, `${title}_v${version}.pdf`);
  const latestPath = join(folder, 'latest.pdf');
  const tempRoot = join(ROOT, '.scratch', `learning-pdf-${handbook.id}-${Date.now()}`);
  const generated = existsSync(versionedPath) && readFileSync(versionedPath).length > 1024
    ? {
        path: versionedPath,
        size_bytes: readFileSync(versionedPath).length,
        sha256: sha256(versionedPath),
      }
    : await renderPdf({
        handbook,
        projectTitle: project?.title || '',
        outputPath: versionedPath,
        tempRoot,
        documentLabel,
        publisherLabel,
      });
  const latestStaging = `${latestPath}.tmp-${process.pid}`;
  copyFileSync(versionedPath, latestStaging);
  if (existsSync(latestPath)) {
    const previous = join(folder, 'latest.previous.pdf');
    if (existsSync(previous)) rmSync(previous, { force: true });
    renameSync(latestPath, previous);
  }
  renameSync(latestStaging, latestPath);
  return {
    ...generated,
    folder,
    latest_path: latestPath,
    latest_sha256: sha256(latestPath),
  };
}
