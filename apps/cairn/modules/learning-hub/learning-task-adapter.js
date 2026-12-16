import { buildLearningTaskContent, learningTaskAdapterSupports } from './learning-task-content.js';
import { renderLearningTaskContent } from './learning-task-content-view.js';

export const learningTaskAdapter = {
  domain: 'learning',

  supports(task) {
    return learningTaskAdapterSupports(task);
  },

  async loadContent(task, { signal, workspace, repositories } = {}) {
    let current = workspace;
    if (!current && repositories?.tasks?.workspace) {
      current = await repositories.tasks.workspace(task.task_id, { signal });
    }
    const payload = current?.domain_payload;
    if (payload?.domain === 'learning'
      && payload?.type === 'learning_task_content'
      && payload?.data?.domain === 'learning') {
      return payload.data;
    }
    return buildLearningTaskContent(task, { learningIndex: {}, blocks: [] });
  },

  renderContent(root, content, context = {}) {
    return renderLearningTaskContent(root, content, context);
  },
};

export function createLearningTaskAdapter() {
  return learningTaskAdapter;
}
