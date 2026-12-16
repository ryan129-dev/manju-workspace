import {readJSON, readProject} from './workbench-api.js';
import {route} from './workbench-routes.js';
import {create, link, button, notice, picture, heading, videoSpecs} from './workbench-ui.js';

const ui = {create, link, button, route, notice, picture, heading, videoSpecs};

async function projects(body, target, signal) {
  const [{showProjects}, data] = await Promise.all([
    import('./project-views.js'), readProject(target.id, signal),
  ]);
  if (!signal.aborted) await showProjects(body, target, data, signal);
}

async function skills(body, target, signal, scopeProject) {
  const [{showSkills}, data] = await Promise.all([
    import('./skills.js'), readJSON('/api/skills', signal),
  ]);
  if (signal.aborted) return;
  await showSkills(body, data.skills, target.skill, signal, {...ui, scopeProject}, target.subject, target.manuscript);
}

async function experience(body, target, signal) {
  if (target.lesson === 'review') {
    const {showReview} = await import('./study-review.js');
    if (!signal.aborted) await showReview(body, target.study, signal, ui);
  } else if (target.lesson === 'fights') {
    const {showFightLibrary} = await import('./fight-library.js');
    if (!signal.aborted) showFightLibrary(body, target.study, signal, ui);
  } else {
    const {showExperience} = await import('./experience.js');
    if (!signal.aborted) showExperience(body, target.lesson, signal, ui, target.study);
  }
}

async function prompts(body, target, signal) {
  const [{showPrompts}, data] = await Promise.all([
    import('./video-prompts.js'), readJSON('/api/video-prompts', signal),
  ]);
  if (!signal.aborted) return showPrompts(body, data, signal, ui).select;
}

async function models(body, target, signal) {
  const {showModels} = await import('./models.js');
  if (signal.aborted) return;
  const view = await showModels(body, signal, ui);
  if (!signal.aborted) return next => view.select(next.key);
}

async function remix(body, target, signal) {
  const {showRemix} = await import('./remix.js');
  if (!signal.aborted) await showRemix(body, target, signal);
}

const library = {
  mount: projects, loading: '正在读取项目…', error: '暂时无法读取项目。',
};
export const pages = {
  projects: library,
  assets: library,
  skills: {
    mount: skills, styles: ['skills', 'post-desk'],
    loading: '正在读取 Skill…', error: '暂时无法读取 Skill，请检查本机服务。',
  },
  experience: {
    mount: experience, styles: ['experience'],
    loading: '正在读取创作经验…', error: '暂时无法读取创作经验，请刷新后重试。',
  },
  prompts: {
    mount: prompts, styles: ['video-prompts'],
    loading: '正在读取视频 Prompt…', error: '暂时无法读取视频 Prompt，请检查本机服务。',
  },
  models: {
    mount: models, styles: ['models'],
    loading: '正在整理模型能力…', error: '无法读取模型能力，请检查本机服务。',
  },
  remix: {
    mount: remix, styles: ['remix', 'remix-gallery'],
    loading: '正在读取复刻记录…', error: '暂时无法读取复刻记录，请检查本机服务。',
  },
};
