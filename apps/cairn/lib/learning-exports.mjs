import { spawn } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

import { writeLocalConfig } from './local-config.mjs';
import { describeLocalDir } from './routes/localdirs.mjs';

export function defaultLearningExportDir(env = process.env) {
  const home = env.USERPROFILE || homedir();
  return join(home, 'Desktop', 'Learning Exports');
}

export function resolveLearningExportDir(dataDir, { env = process.env, create = true } = {}) {
  const configured = describeLocalDir('learning_exports', { dataDir, env });
  const directory = configured?.is_dir
    ? configured.dir
    : defaultLearningExportDir(env);
  if (create) mkdirSync(directory, { recursive: true });
  if (!existsSync(directory)) {
    throw new Error('Learning PDF export directory does not exist');
  }
  if (!configured?.is_dir) {
    writeLocalConfig(
      { learning_exports_dir: directory },
      { dataDir, env },
    );
  }
  return directory;
}

export function learningExportFolderName(project = {}) {
  const offering = project?.portfolio_context?.course_offering;
  if (offering?.course_code) return String(offering.course_code);
  const domain = project?.portfolio_context?.learning_domain;
  if (domain?.key) {
    return {
      english_toefl: 'TOEFL',
      programming: 'Programming',
      basic_cs: 'Computer_Science',
      ai_agent: 'AI_and_Agent',
    }[domain.key] || domain.key;
  }
  return project?.title || 'Learning';
}

export function openLocalPath(path) {
  const target = String(path || '').trim();
  if (!target || !existsSync(target)) {
    return { ok: false, error: 'external file or folder is missing' };
  }
  const child = spawn('explorer.exe', [target], {
    detached: true,
    windowsHide: true,
    stdio: 'ignore',
  });
  child.unref();
  return { ok: true };
}
