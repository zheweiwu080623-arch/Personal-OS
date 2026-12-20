import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createResearchRoutes, runResearchAction } from '../lib/routes/research.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (!condition) failures += 1;
  console.log(`${condition ? 'PASS' : 'FAIL'} ${label}${!condition && detail ? ` -- ${detail}` : ''}`);
};

const root = mkdtempSync(join(tmpdir(), 'g2r0-research-route-'));
const UOS_RUN_PY = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'systems', 'university-os', 'run.py');
const uosData = join(root, 'uos-data');
const cairnData = join(root, 'cairn-data');
mkdirSync(join(cairnData, 'capabilities'), { recursive: true });
mkdirSync(uosData, { recursive: true });
writeFileSync(join(cairnData, 'capabilities', '_uos.json'), JSON.stringify({
  python: process.env.UNIVERSITY_OS_PYTHON || 'python',
  run_py: UOS_RUN_PY,
  data_dir: uosData,
  flags: ['-X', 'utf8'],
}, null, 2));

const responses = [];
const sendJson = (res, status, body) => {
  res.status = status;
  res.body = body;
  responses.push({ status, body });
  return body;
};
let nextBody = {};
const readBody = async () => nextBody;
const routes = createResearchRoutes({
  dataDir: cairnData,
  sendJson,
  readBody,
});
const request = (method) => ({ method });
const url = (pathname) => ({ pathname, searchParams: new URLSearchParams('') });

try {
  const unknown = await runResearchAction('run_anything', {}, {
    runtime: {
      python: process.env.UNIVERSITY_OS_PYTHON || 'python',
      runPy: UOS_RUN_PY,
      dataDir: uosData,
      flags: ['-X', 'utf8'],
      missing: [],
    },
  });
  ok('unknown Research action is rejected before spawning',
    unknown.ok === false && unknown.code === 'VALIDATION_ERROR');

  const home = await routes.handleResearch(request('GET'), {}, url('/api/research/home'));
  ok('Research home is available through the fixed UOS bridge',
    home.ok === true && home.data.counts.projects === 0,
    JSON.stringify(home));

  nextBody = {
    title: 'Route test project',
    research_area: 'Agent memory',
    stage: 'EXPLORATION',
    maturity: 'IDEA_ONLY',
  };
  const created = await routes.handleResearch(request('POST'), {}, url('/api/research/projects'));
  ok('Research project creation posts through the bridge',
    created.ok === true && created.data.title === 'Route test project',
    JSON.stringify(created));

  const detail = await routes.handleResearch(
    request('GET'),
    {},
    url(`/api/research/projects/${encodeURIComponent(created.data.id)}`),
  );
  ok('Research project detail is readable after creation',
    detail.ok === true && detail.data.project.id === created.data.id);

  const candidates = await runResearchAction('record_research_literature_candidates', {
    project_id: created.data.id,
    source_trace: { query: 'agent memory', matched: 1 },
    candidates: [{
      title: 'Candidate paper',
      arxiv_id: '2608.15008',
      arxiv_version: 'v2',
      url: 'https://arxiv.org/abs/2608.15008',
    }],
  }, {
    runtime: {
      python: process.env.UNIVERSITY_OS_PYTHON || 'python',
      runPy: UOS_RUN_PY,
      dataDir: uosData,
      flags: ['-X', 'utf8'],
      missing: [],
    },
  });
  const homeWithCandidate = await routes.handleResearch(request('GET'), {}, url('/api/research/home'));
  ok('Search candidates are persisted without becoming imported papers',
    candidates.ok === true
      && homeWithCandidate.data.counts.literature_candidates === 1
      && homeWithCandidate.data.counts.literature === 0,
    JSON.stringify(homeWithCandidate));

  nextBody = {
    project_id: created.data.id,
    text: 'Does source evidence improve continuity?',
    status: 'CANDIDATE',
  };
  const question = await routes.handleResearch(request('POST'), {}, url('/api/research/questions'));
  ok('Research question creation is bounded to the closed action set',
    question.ok === true && question.data.status === 'CANDIDATE');

  nextBody = {
    title: 'Task-Adaptive Evaluation for Agent Analysis',
    summary: 'Compare fixed and adaptive rubrics.',
    status: 'QUESTION_CANDIDATE',
  };
  const idea = await routes.handleResearch(request('POST'), {}, url('/api/research/ideas'));
  nextBody = { next_action: 'Review candidate brief.' };
  const updatedIdea = await routes.handleResearch(
    request('PATCH'),
    {},
    url(`/api/research/ideas/${encodeURIComponent(idea.data.id)}`),
  );
  const homeWithIdea = await routes.handleResearch(request('GET'), {}, url('/api/research/home'));
  ok('Separate research idea is persisted without creating another project',
    idea.ok === true
      && updatedIdea.data.version === 2
      && homeWithIdea.data.counts.projects === 1
      && homeWithIdea.data.counts.research_ideas === 1);

  nextBody = {
    project_id: created.data.id,
    title: 'Route-test reading paper',
    authors: ['Route Tester'],
    source_state: 'INSPECTED',
    url: 'https://example.org/paper',
  };
  const literature = await routes.handleResearch(request('POST'), {}, url('/api/research/literature'));
  nextBody = {
    notes: {
      problem: 'Test problem',
      main_contribution: 'Test contribution',
      method: 'Test method',
      main_findings: 'Test finding',
      limitations: [],
      page_section_refs: [{ location: 'p. 1', note: 'Test reference' }],
    },
  };
  await routes.handleResearch(
    request('POST'),
    {},
    url(`/api/research/literature/${encodeURIComponent(literature.data.id)}/notes`),
  );
  nextBody = {
    status: 'READING',
    priority: 'TIER_A',
    chinese_summary: '中文导读。',
    reading_sections: [{
      location: 'p. 1',
      why_it_matters: '测试页面引用映射。',
      questions: ['读完后能解释什么？'],
    }],
  };
  const reading = await routes.handleResearch(
    request('PATCH'),
    {},
    url(`/api/research/literature/${encodeURIComponent(literature.data.id)}/reading`),
  );
  ok('Literature reading progress is versioned separately from full-text inspection',
    reading.ok === true
      && reading.data.reading.status === 'READING'
      && reading.data.reading.priority === 'TIER_A'
      && reading.data.source_state === 'NOTES_CREATED');

  nextBody = {
    target_type: 'QUESTION',
    target_id: question.data.id,
    decision: 'ACCEPTED',
    reason: 'Route-test user decision',
    decision_maker: 'USER',
  };
  const decision = await routes.handleResearch(request('POST'), {}, url('/api/research/decisions'));
  ok('Research decisions are persisted with their reason',
    decision.ok === true && decision.data.reason === 'Route-test user decision');

  nextBody = {
    project_id: created.data.id,
    title: 'Public route-test dataset',
    source_url: 'https://example.org/public-dataset',
    license: 'MIT',
    version: 'v1',
    source_state: 'DISCOVERED',
    privacy_classification: 'PUBLIC',
  };
  const dataset = await routes.handleResearch(request('POST'), {}, url('/api/research/datasets'));
  nextBody = {
    benchmark_role: 'PRIMARY',
    assessment_status: 'SUITABLE_LIMITED_PILOT',
    assessment_reason: 'Route test assessment',
  };
  const updatedDataset = await routes.handleResearch(
    request('PATCH'),
    {},
    url(`/api/research/datasets/${encodeURIComponent(dataset.data.id)}`),
  );
  ok('Dataset benchmark role and assessment are versioned',
    updatedDataset.ok === true
      && updatedDataset.data.benchmark_role === 'PRIMARY'
      && updatedDataset.data.assessment_status === 'SUITABLE_LIMITED_PILOT'
      && updatedDataset.data.record_version === 2);
  nextBody = {
    project_id: created.data.id,
    question_id: question.data.id,
    objective: 'Route-test protocol',
    dataset_ref: dataset.data.id,
    baselines: ['baseline'],
    metrics: ['accuracy'],
    status: 'DRAFT',
  };
  const protocol = await routes.handleResearch(request('POST'), {}, url('/api/research/protocols'));
  nextBody = {
    target_type: 'PROTOCOL',
    target_id: protocol.data.id,
    decision: 'ACCEPTED',
    reason: 'User reviewed the protocol',
    decision_maker: 'USER',
  };
  await routes.handleResearch(request('POST'), {}, url('/api/research/decisions'));
  nextBody = { status: 'READY' };
  const ready = await routes.handleResearch(
    request('PATCH'),
    {},
    url(`/api/research/protocols/${encodeURIComponent(protocol.data.id)}`),
  );
  ok('A protocol can become READY only after an explicit USER decision',
    ready.ok === true && ready.data.status === 'READY' && ready.data.version === 2);

  nextBody = {
    title: 'Second Research Topic',
    research_area: 'Human computer interaction',
    research_question: 'How do users resume interrupted work?',
    tags: ['hci', 'resume'],
    seed_literature: [{ title: 'Seed Paper' }],
  };
  const topicCreated = await routes.handleResearch(
    request('POST'),
    {},
    url('/api/research/topics'),
  );
  ok('A research topic can be created with question, tags and seed literature',
    topicCreated.ok === true
      && topicCreated.data.project.tags.includes('hci')
      && topicCreated.data.question.text === 'How do users resume interrupted work?'
      && topicCreated.data.literature.length === 1
      && topicCreated.data.literature[0].source_state === 'METADATA_RETRIEVED',
    JSON.stringify(topicCreated));
  const topicList = await routes.handleResearch(
    request('GET'),
    {},
    url('/api/research/topics'),
  );
  ok('GET /api/research/topics lists every topic from the same UOS store',
    topicList.ok === true
      && Array.isArray(topicList.data.topics)
      && topicList.data.topics.length >= 2
      && topicList.data.topics.some((row) => row.title === 'Second Research Topic'),
    JSON.stringify(topicList));

  const invalid = await routes.handleResearch(
    request('GET'),
    {},
    url('/api/research/projects/does-not-exist'),
  );
  ok('Unknown research project maps UOS NOT_FOUND to HTTP 404',
    invalid.code === 'NOT_FOUND' && responses.at(-1).status === 404,
    JSON.stringify(invalid));
} finally {
  try { rmSync(root, { recursive: true, force: true }); } catch { /* temp cleanup */ }
}

console.log(failures ? `research-route.test: FAIL (${failures})` : 'research-route.test: PASS');
process.exit(failures ? 1 : 0);
