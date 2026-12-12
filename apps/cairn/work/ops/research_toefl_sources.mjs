import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { run as httpGet } from '../../lib/capabilities/impl/http.get.mjs';

const ROOT = resolve(import.meta.dirname, '..', '..');
const DATA_ROOT = join(ROOT, 'data', 'learning-sources', 'toefl-2026-format');
const SNAPSHOT_ROOT = join(DATA_ROOT, 'snapshots');
const OUTPUT_ROOT = resolve(
  ROOT,
  '..',
  'outputs',
  'POS-LC-LD-G1-G-CONTEXTUAL-TOEFL-PDF-QQ-2026-11-21',
  'research',
);

const SOURCES = [
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/content.html?version=after-jan-2026',
    title: 'TOEFL iBT Test Content',
    authority: 'ETS_OFFICIAL',
    resource_type: 'format',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/content/reading.html?version=after-jan-2026',
    title: 'TOEFL iBT Reading',
    authority: 'ETS_OFFICIAL',
    resource_type: 'section_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/content/listening.html?version=after-jan-2026',
    title: 'TOEFL iBT Listening',
    authority: 'ETS_OFFICIAL',
    resource_type: 'section_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/content/speaking.html?version=after-jan-2026',
    title: 'TOEFL iBT Speaking',
    authority: 'ETS_OFFICIAL',
    resource_type: 'section_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/content/writing.html?version=after-jan-2026',
    title: 'TOEFL iBT Writing',
    authority: 'ETS_OFFICIAL',
    resource_type: 'section_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/scores/understand-scores.html',
    title: 'Understanding TOEFL iBT Scores',
    authority: 'ETS_OFFICIAL',
    resource_type: 'score_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/institutions/ibt/score-scale-update.html',
    title: 'TOEFL iBT Score Scale Update',
    authority: 'ETS_OFFICIAL',
    resource_type: 'score_scale_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/institutions/blog/why-1-to-6-score-scale.html',
    title: 'Why TOEFL iBT Updated the Score Scale',
    authority: 'ETS_OFFICIAL',
    resource_type: 'score_scale_guidance',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/about/overview.html',
    title: 'TOEFL iBT Test Overview and FAQ',
    authority: 'ETS_OFFICIAL',
    resource_type: 'test_overview',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/faq/test-preparation.html',
    title: 'TOEFL iBT Test Preparation FAQ',
    authority: 'ETS_OFFICIAL',
    resource_type: 'preparation_faq',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/teachers-advisors-agents/ibt/teaching/upcoming-updates-jan-2026.html',
    title: 'Official TOEFL iBT January 2026 Updates',
    authority: 'ETS_OFFICIAL',
    resource_type: 'official_update',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/prepare.html',
    title: 'Prepare for the TOEFL iBT Test',
    authority: 'ETS_OFFICIAL',
    resource_type: 'preparation_index',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/prepare/sample-test-jan-2026-1.html',
    title: 'TOEFL Sample Test January 2026 - 1',
    authority: 'ETS_OFFICIAL',
    resource_type: 'official_sample_landing',
    free: true,
  },
  {
    url: 'https://ibt2-toefl-pt.ets.org/dg?code=A01&tst=TELENKSAM',
    title: 'Official TOEFL Interactive Sample',
    authority: 'ETS_OFFICIAL',
    resource_type: 'official_interactive_sample',
    free: true,
    metadata_only_reason: 'The official preparation page links to this interactive test experience; completing it requires an interactive browser session.',
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/prepare/sample-test-jan-2026-2.html',
    title: 'TOEFL Sample Test January 2026 - 2',
    authority: 'ETS_OFFICIAL',
    resource_type: 'official_sample_landing',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/register/how-to-register.html',
    title: 'TOEFL iBT Registration',
    authority: 'ETS_OFFICIAL',
    resource_type: 'registration',
    free: true,
  },
  {
    url: 'https://www.ets.org/toefl/test-takers/ibt/test-day.html',
    title: 'TOEFL iBT Test Day',
    authority: 'ETS_OFFICIAL',
    resource_type: 'test_day',
    free: true,
  },
  {
    url: 'https://owl.purdue.edu/owl/general_writing/academic_writing/index.html',
    title: 'Purdue OWL Academic Writing',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'writing_reference',
    free: true,
  },
  {
    url: 'https://owl.purdue.edu/owl/general_writing/academic_writing/establishing_arguments/index.html',
    title: 'Purdue OWL Establishing Arguments',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'writing_reference',
    free: true,
  },
  {
    url: 'https://www.eapfoundation.com/reading/',
    title: 'EAP Foundation Reading',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'reading_strategy',
    free: true,
  },
  {
    url: 'https://www.eapfoundation.com/listening/',
    title: 'EAP Foundation Listening',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'listening_strategy',
    free: true,
  },
  {
    url: 'https://www.eapfoundation.com/listening/notetaking/',
    title: 'EAP Foundation Note-taking',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'note_taking',
    free: true,
  },
  {
    url: 'https://www.eapfoundation.com/speaking/',
    title: 'EAP Foundation Speaking',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'speaking_strategy',
    free: true,
  },
  {
    url: 'https://www.eapfoundation.com/writing/',
    title: 'EAP Foundation Writing',
    authority: 'PUBLIC_EDUCATIONAL',
    resource_type: 'writing_strategy',
    free: true,
  },
];

const DISCOVERY_TERMS = [
  '/toefl/test-takers/ibt/about/content',
  '/toefl/test-takers/ibt/about/overview',
  '/toefl/test-takers/ibt/prepare',
  'sample-test-jan-2026',
  '/toefl/test-takers/ibt/scores/',
  '/toefl/test-takers/ibt/faq/test-preparation',
  '/toefl/institutions/ibt/score-scale-update',
  '/toefl/institutions/blog/why-1-to-6-score-scale',
  '/toefl/teachers-advisors-agents/ibt/teaching/upcoming-updates-jan-2026',
];

const GRAPE_SEARCH_TERMS = [
  '托福真题',
  '托福机经',
  '新托福',
  '2026 托福改版',
  '2026.1.21 之后托福',
  '新版 TOEFL Reading',
  '新版 TOEFL Listening',
  '新版 TOEFL Speaking',
  '新版 TOEFL Writing',
  '托福考场回忆',
  '托福考试经验',
];

function decodeEntities(value) {
  return String(value || '')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&#8211;|&ndash;/gi, '-')
    .replace(/&#(\d+);/g, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([0-9a-f]+);/gi, (_, code) => String.fromCodePoint(parseInt(code, 16)));
}

function htmlText(html) {
  const withoutHidden = String(html || '')
    .replace(/<script\b[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style\b[\s\S]*?<\/style>/gi, ' ')
    .replace(/<noscript\b[\s\S]*?<\/noscript>/gi, ' ')
    .replace(/<svg\b[\s\S]*?<\/svg>/gi, ' ');
  const text = withoutHidden
    .replace(/<(?:br|\/p|\/li|\/h[1-6]|\/tr|\/table|\/section|\/article)\b[^>]*>/gi, '\n')
    .replace(/<[^>]+>/g, ' ');
  return decodeEntities(text)
    .replace(/\r/g, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n[ \t]+/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function titleOf(html, fallback = '') {
  const match = String(html || '').match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return match ? decodeEntities(match[1].replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim() : fallback;
}

function coverage(text) {
  const lower = String(text || '').toLowerCase();
  const terms = [
    'Complete the Words',
    'Read in Daily Life',
    'Read an Academic Passage',
    'Listen and Choose a Response',
    'Listen to a Conversation',
    'Listen to an Announcement',
    'Listen to an Academic Talk',
    'Build a Sentence',
    'Write an Email',
    'Write for an Academic Discussion',
    'Listen and Repeat',
    'Take an Interview',
    'half point',
    '1-6',
    '0-120',
  ];
  return terms.filter((term) => lower.includes(term.toLowerCase()));
}

function sha256(value) {
  return createHash('sha256').update(value).digest('hex').toUpperCase();
}

mkdirSync(SNAPSHOT_ROOT, { recursive: true });
mkdirSync(OUTPUT_ROOT, { recursive: true });

const checkedAt = new Date().toISOString();
const manifest = [];
for (const [index, source] of SOURCES.entries()) {
  const result = await httpGet({
    url: source.url,
    mode: 'text',
    timeout_ms: 45000,
    max_chars: 1000000,
  });
  const html = String(result.text || '');
  const text = htmlText(html);
  const id = `toeflsrc_${sha256(source.url).slice(0, 12).toLowerCase()}`;
  const metadataOnly = Boolean(source.metadata_only_reason);
  const inspected = !metadataOnly && Boolean(result.ok && text.length >= 500);
  const record = {
    id,
    schema: 'uos.learning.toefl-source.v1',
    owner: 'CAIRN',
    title: titleOf(html, source.title) || source.title,
    publisher: source.authority === 'ETS_OFFICIAL' ? 'ETS' : 'Public educational source',
    url: source.url,
    final_url: result.url || source.url,
    authority: source.authority,
    resource_type: source.resource_type,
    free: source.free,
    paid_purchase_required: false,
    http_status: result.status || 0,
    retrieved: Boolean(result.ok),
    inspected,
    inspection_state: metadataOnly ? 'METADATA_ONLY' : (
      inspected ? 'INSPECTED' : (result.ok ? 'RETRIEVED' : 'RETRIEVAL_FAILED')
    ),
    checked_at: checkedAt,
    text_chars: text.length,
    content_sha256: sha256(text),
    snapshot_ref: '',
    task_coverage: coverage(text),
    error: result.error || '',
    notes: metadataOnly
      ? source.metadata_only_reason
      : (result.ok
        ? 'Sanitized text snapshot from the existing Cairn http.get capability; scripts/styles removed.'
        : 'No contents were treated as inspected.'),
  };
  if (result.ok && text) {
    const snapshotPath = join(SNAPSHOT_ROOT, `${id}.txt`);
    writeFileSync(snapshotPath, `${source.url}\n\n${text}\n`, 'utf8');
    record.snapshot_ref = `cairn:learning-source:${id}`;
    writeFileSync(join(OUTPUT_ROOT, `${String(index + 1).padStart(2, '0')}_${id}.txt`), text, 'utf8');
  }
  manifest.push(record);
}

const sitemapResult = await httpGet({
  url: 'https://www.ets.org/sitemap.xml',
  mode: 'text',
  timeout_ms: 45000,
  max_chars: 1000000,
});
const sitemapXml = String(sitemapResult.text || '');
const sitemapUrls = [...sitemapXml.matchAll(/<loc>([\s\S]*?)<\/loc>/gi)]
  .map((match) => decodeEntities(match[1]).trim())
  .filter(Boolean);
const discoveryCandidates = [...new Set(
  sitemapUrls.filter((url) => DISCOVERY_TERMS.some((term) => url.includes(term))),
)].sort();
const inventoriedUrls = new Set(SOURCES.map((source) => source.url));
const discoveredNotInventoried = discoveryCandidates.filter((url) => !inventoriedUrls.has(url));

const grapeCaptureRoot = resolve(ROOT, '..', 'university-os', 'personal', 'resources', 'captures');
let grapeCaptureFiles = [];
try {
  grapeCaptureFiles = readdirSync(grapeCaptureRoot)
    .filter((name) => /^cap_.*\.json$/i.test(name));
} catch {
  grapeCaptureFiles = [];
}
const grapeCaptures = [];
for (const name of grapeCaptureFiles) {
  try {
    const record = JSON.parse(readFileSync(join(grapeCaptureRoot, name), 'utf8'));
    const page = String(record.html || '');
    const toeflSpecificMatches = (page.match(/托福|toefl|tpo/gi) || []).length;
    grapeCaptures.push({
      id: String(record.id || name.replace(/\.json$/i, '')),
      url: String(record.url || ''),
      kind: String(record.kind || ''),
      captured_at: String(record.captured_at || ''),
      bytes: Number(record.bytes || page.length || 0),
      sha256: String(record.sha256 || ''),
      toefl_specific_text_matches: toeflSpecificMatches,
    });
  } catch {
    grapeCaptures.push({
      id: name.replace(/\.json$/i, ''),
      url: '',
      kind: 'unreadable',
      captured_at: '',
      bytes: 0,
      sha256: '',
      toefl_specific_text_matches: 0,
    });
  }
}
grapeCaptures.sort((a, b) => b.captured_at.localeCompare(a.captured_at));
const post2026GrapeCapture = grapeCaptures.find((row) => {
  if (!row.captured_at) return false;
  const normalized = row.captured_at.replace(' ', 'T');
  return normalized >= '2026-01-21';
});

const grapeLimit = {
  checked_at: checkedAt,
  status: 'UNAVAILABLE',
  access_method_attempted: 'Existing local read-only bridge captures; no credential extraction and no browser UI automation.',
  reason: 'The bridge contains only default torrent-list/account captures; it does not contain an authenticated TOEFL query result page.',
  actual_posts_inspected: 0,
  fabricated_records: 0,
  captures: grapeCaptures,
  has_post_2026_capture: Boolean(post2026GrapeCapture),
  toefl_specific_text_matches: grapeCaptures.reduce(
    (sum, row) => sum + Number(row.toefl_specific_text_matches || 0),
    0,
  ),
  supported_import_path: 'Use the existing Cairn Grape Bridge from an authenticated TOEFL search result page, then rerun import.',
};

const backgroundSearch = {
  schema: 'uos.learning.toefl-background-search.v1',
  checked_at: checkedAt,
  owner: 'CAIRN',
  mode: 'HEADLESS_PUBLIC_WEB_AND_LOCAL_READ_ONLY_CAPTURE_AUDIT',
  paid_search_api_used: false,
  paid_provider_call_used: false,
  browser_ui_automation_used: false,
  credential_extraction_used: false,
  official_sitemap: {
    url: 'https://www.ets.org/sitemap.xml',
    http_status: Number(sitemapResult.status || 0),
    retrieved: Boolean(sitemapResult.ok),
    total_urls: sitemapUrls.length,
    matching_candidate_urls: discoveryCandidates.length,
    candidates: discoveryCandidates,
    inventoried_source_urls: SOURCES.map((source) => source.url),
    discovered_but_not_inventoried: discoveredNotInventoried,
  },
  grape: {
    ...grapeLimit,
    requested_queries: GRAPE_SEARCH_TERMS.map((query) => ({
      query,
      status: 'NOT_EXECUTED_NO_AUTHENTICATED_SEARCH_CAPTURE',
    })),
  },
  findings: [
    {
      label: 'OFFICIAL FACT',
      statement: 'ETS 2026-format content page lists Reading 50 items / 30 minutes, Listening 47 / 29, Writing 12 / 23, and Speaking 11 / 8; the test is adaptive, so item counts and time may vary, and ETS advises allowing about two hours.',
      evidence_ref: 'cairn:web:toefl-2026-format',
    },
    {
      label: 'OFFICIAL FACT',
      statement: 'ETS says the updated 1-6 scale started on 2026-01-21, uses half-point increments, and provides a 0-120 comparable overall score during a two-year transition period.',
      evidence_ref: 'cairn:web:toefl-score-scale-update',
    },
    {
      label: 'DISCOVERY RESULT',
      statement: 'The ETS sitemap exposes current official format, score-scale, sample-test and preparation FAQ pages without requiring a search provider.',
      evidence_ref: 'cairn:web:ets-sitemap',
    },
    {
      label: 'COMMUNITY OBSERVATION',
      statement: 'No authenticated 葡萄 TOEFL search result capture was available. Default-list captures are not treated as evidence of zero site-wide posts.',
      evidence_ref: 'cairn:grape:read-only-captures',
    },
  ],
  limitations: [
    'The official interactive sample and full-length practice experiences require an interactive browser flow; their landing pages are indexed, but no question was treated as answered.',
    'A site-wide 葡萄 result count cannot be inferred from a default page or an account page.',
    'No paid search API, model provider, TOEFL product or subscription was used.',
  ],
};

const output = {
  schema: 'uos.learning.toefl-source-inventory.v1',
  research_date: '2026-11-21',
  baseline_format: 'TOEFL iBT after 2026-01-21',
  owner: 'CAIRN',
  sources: manifest,
  sjtu_grape: grapeLimit,
  background_search: {
    checked_at: backgroundSearch.checked_at,
    mode: backgroundSearch.mode,
    official_sitemap_candidates: backgroundSearch.official_sitemap.matching_candidate_urls,
    grape_capture_count: grapeCaptures.length,
    grape_toefl_specific_text_matches: grapeLimit.toefl_specific_text_matches,
  },
  limitations: [
    'The available SJTU 葡萄 bridge captures are default/account pages, not an authenticated TOEFL search result page; this is not evidence that the site contains zero TOEFL posts.',
    'Legacy TOEFL material is excluded from 2026 task-format statistics.',
    'Official sample landing pages and the Interactive Sample entry were inspected, but their interactive widgets may require a browser session and were not counted as answered practice tests.',
    'No paid TOEFL product was purchased.',
  ],
};

writeFileSync(join(DATA_ROOT, 'manifest.json'), JSON.stringify(output, null, 2), 'utf8');
writeFileSync(join(OUTPUT_ROOT, 'TOEFL_SOURCE_INVENTORY.json'), JSON.stringify(output, null, 2), 'utf8');
writeFileSync(join(DATA_ROOT, 'background-search.json'), JSON.stringify(backgroundSearch, null, 2), 'utf8');
writeFileSync(join(OUTPUT_ROOT, 'TOEFL_BACKGROUND_SEARCH.json'), JSON.stringify(backgroundSearch, null, 2), 'utf8');
writeFileSync(join(OUTPUT_ROOT, 'TOEFL_BACKGROUND_SEARCH.md'), [
  '# TOEFL Background Source Search',
  '',
  `- Checked: ${backgroundSearch.checked_at}`,
  `- Mode: \`${backgroundSearch.mode}\``,
  '- Paid search API: **NO**',
  '- Paid model/provider call: **NO**',
  '- Browser UI automation: **NO**',
  '- Credential extraction: **NO**',
  '',
  '## Official discovery',
  '',
  `ETS sitemap returned HTTP ${backgroundSearch.official_sitemap.http_status} with ${sitemapUrls.length} URLs. `,
  `${discoveryCandidates.length} TOEFL format, preparation, score-scale or sample-test pages matched the bounded discovery rules.`,
  '',
  '## Confirmed findings',
  '',
  ...backgroundSearch.findings.map((row) => `- **${row.label}**: ${row.statement}`),
  '',
  '## SJTU 葡萄',
  '',
  `Read-only bridge captures found: ${grapeCaptures.length}. `,
  `TOEFL-specific text matches across those default/account captures: ${grapeLimit.toefl_specific_text_matches}. `,
  'This is not a site-wide search result count. The available captures are not a TOEFL query result page, so `post_2026_grape_records` remains zero rather than being fabricated.',
  '',
  '## Limitations',
  '',
  ...backgroundSearch.limitations.map((item) => `- ${item}`),
  '',
].join('\n'), 'utf8');
console.log(JSON.stringify({
  ok: true,
  sources: manifest.length,
  inspected: manifest.filter((row) => row.inspected).length,
  metadata_only: manifest.filter((row) => row.inspection_state === 'METADATA_ONLY').length,
  failed: manifest.filter((row) => !row.retrieved).length,
  official_sitemap_candidates: discoveryCandidates.length,
  grape_captures: grapeCaptures.length,
  grape_toefl_specific_text_matches: grapeLimit.toefl_specific_text_matches,
  data_manifest: join(DATA_ROOT, 'manifest.json'),
}, null, 2));
