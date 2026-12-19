import { ArtifactRepository } from './artifact-repository.js';
import { HierarchyRepository } from './hierarchy-repository.js';
import { InboxRepository } from './inbox-repository.js';
import { ProjectRepository } from './project-repository.js';
import { TaskRepository } from './task-repository.js';
import { WorkflowRepository } from './workflow-repository.js';

export function createRepositories(api) {
  return {
    projects: new ProjectRepository(api),
    hierarchies: new HierarchyRepository(api),
    tasks: new TaskRepository(api),
    workflows: new WorkflowRepository(api),
    artifacts: new ArtifactRepository(api),
    inbox: new InboxRepository(api),
  };
}
