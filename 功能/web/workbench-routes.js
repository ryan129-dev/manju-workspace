import {projectForSkill, skillPage} from './skill-hub.js';

export function route(id, tab = '', item = '') {
  return '#projects/' + encodeURIComponent(id) + (tab ? '/' + tab : '') + (item ? '/' + encodeURIComponent(item) : '');
}

export function legacyDestination({legacy, item}, currentId) {
  return currentId === 'main' ? '#projects' : route(currentId, legacy === 'canvas' ? 'shots' : 'script', item);
}

// Decode one segment at a time. A study key can itself contain an encoded slash.
export function readRoute(hash) {
  const [page, first, second, third] = hash.replace(/^#/, '').split('/');
  const decode = part => part && decodeURIComponent(part);
  try {
    switch (page) {
      case 'projects':
        if (first) return {page, id: decode(first), tab: second, item: decode(third)};
        break;
      case 'videos': return {page: 'projects', videosOnly: true};
      case 'assets': return {page, id: 'main', tab: first};
      case 'canvas':
      case 'script': return {page: 'projects', legacy: page, item: decode(first)};
      case 'skills': return {page, skill: decode(first), subject: decode(second), manuscript: decode(third)};
      case 'remix': return {page, flow: first, step: second, item: third};
      case 'prompts': return {page, project: decode(first), video: decode(second)};
      case 'models': return {page, key: decode(first)};
      case 'experience':
        if (first === 'authors') return {page: 'skills', skill: 'manju-authors', subject: decode(second)};
        return {page, lesson: decode(first), study: decode(second)};
    }
  } catch (error) {
    if (!(error instanceof URIError)) throw error;
  }
  return {page: 'projects'};
}

export function navigationFor(target) {
  if (target.page === 'skills') {
    const page = skillPage(target.skill);
    const group = page?.group;
    const selector = !group ? '.library-entry' : group === 'experience'
      ? '.experience-entry' : '[data-skill="' + group + '"]';
    return {selector, project: projectForSkill(page, target.subject)};
  }
  const entries = {
    projects: '.library-entry', assets: '.asset-entry', prompts: '.prompt-entry',
    models: '.model-entry', experience: '.experience-entry', remix: '[data-skill="remix"]',
  };
  return {selector: entries[target.page], project: target.page === 'projects' ? target.id : undefined};
}
