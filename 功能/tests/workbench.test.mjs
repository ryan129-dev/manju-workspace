import test from 'node:test';
import assert from 'node:assert/strict';
import {readProject} from '../web/workbench-api.js';
import {createNavigator} from '../web/workbench-navigation.js';
import {pages} from '../web/workbench-pages.js';
import {legacyDestination, navigationFor, readRoute, route} from '../web/workbench-routes.js';

const project = 'p-0123456789abcdef0123';

test('project and legacy links preserve the shot, script and video project picker', () => {
  const shot = 'SH:04.1';
  const hash = route(project, 'shots', shot);
  assert.deepEqual(readRoute(hash), {page: 'projects', id: project, tab: 'shots', item: shot});
  assert.equal(legacyDestination(readRoute('#canvas/SH%3A04.1'), project), hash);
  assert.equal(legacyDestination(readRoute('#script/v2'), project), route(project, 'script', 'v2'));
  assert.equal(legacyDestination(readRoute('#canvas'), 'main'), '#projects');
  assert.deepEqual(readRoute('#videos'), {page: 'projects', videosOnly: true});
  for (const bad of ['', '#', '#unregistered', '#projects/%XY', '#experience/%E0']) {
    assert.deepEqual(readRoute(bad), {page: 'projects'});
  }
});

test('skills, authors, studies and remix time links keep their distinct arguments', () => {
  assert.deepEqual(readRoute('#skills/short-drama-storyboard/' + project + '/working'),
    {page: 'skills', skill: 'short-drama-storyboard', subject: project, manuscript: 'working'});
  const author = readRoute('#experience/authors/' + encodeURIComponent('槐序'));
  assert.deepEqual(author, {page: 'skills', skill: 'manju-authors', subject: '槐序'});
  assert.equal(navigationFor(author).selector, '.experience-entry');
  assert.deepEqual(readRoute('#experience/review/video-main%2Fraw'),
    {page: 'experience', lesson: 'review', study: 'video-main/raw'});
  assert.deepEqual(readRoute('#remix/case-' + project + '/results/~16.25'),
    {page: 'remix', flow: 'case-' + project, step: 'results', item: '~16.25'});
  assert.deepEqual(readRoute('#prompts/main/raw%3A1'), {page: 'prompts', project: 'main', video: 'raw:1'});
  assert.deepEqual(readRoute('#models/foo%2Fbar'), {page: 'models', key: 'foo/bar'});
});

test('only project views and project skill links scope the top navigation', () => {
  for (const link of [route(project), '#skills/post/' + project, '#skills/rea-video/' + project]) {
    assert.equal(navigationFor(readRoute(link)).project, project);
  }
  for (const link of ['#assets/huaixu', '#experience/authors/main', '#skills/short-drama-storyboard/custom',
    '#skills/manju-authors/main', '#skills/wancai-clash/main', '#skills/missing/main', '#models/main', '#remix']) {
    assert.equal(navigationFor(readRoute(link)).project, undefined);
  }
  for (const hash of ['#projects', '#assets', '#experience', '#prompts', '#models', '#skills', '#remix']) {
    const target = readRoute(hash);
    assert.ok(navigationFor(target).selector);
    assert.equal(typeof pages[target.page].mount, 'function');
  }
});

test('obsolete imports and failed requests cannot replace or select a newer page', async () => {
  const slow = Promise.withResolvers();
  const failed = Promise.withResolvers();
  const events = [];
  const signals = [];
  const navigate = createNavigator(({page}, signal) => {
    signals.push(signal);
    if (page === 'models') return slow.promise;
    if (page === 'prompts') return failed.promise;
    events.push(page);
  }, () => events.push('error'));
  const first = navigate(readRoute('#models/first'));
  const second = navigate(readRoute('#prompts/main/clip'));
  await navigate(readRoute('#projects'));
  slow.resolve(() => events.push('stale'));
  failed.reject(new Error('stale'));
  await Promise.all([first, second]);
  assert.deepEqual(events, ['projects']);
  assert.deepEqual(signals.map(s => s.aborted), [true, true, false]);
});

test('loaded detail views reuse their selection until exit, library tabs remount', async () => {
  const mounted = [], selected = [];
  const navigate = createNavigator(({page}, signal) => {
    mounted.push(signal);
    if (page === 'models') return target => selected.push(target.key);
    if (page === 'prompts') return target => selected.push(target.video);
  }, assert.fail);
  for (const hash of ['#models/a', '#models/b', '#prompts/main/c', '#prompts/main/d',
    route(project, 'shots'), route(project, 'videos')]) await navigate(readRoute(hash));
  assert.deepEqual(selected, ['a','b','c','d']);
  assert.deepEqual(mounted.map(s => s.aborted), [true,true,true,false]);
});

test('a failed page is disposed before retrying the same route', async () => {
  const events = [];
  let first;
  const navigate = createNavigator((target, signal) => {
    if (first) return () => events.push('recovered');
    first = signal;
    throw new Error('unavailable');
  }, (target, error) => {
    assert.ok(first.aborted);
    events.push(error.message);
  });
  const target = readRoute('#models');
  await navigate(target);
  await navigate(target);
  assert.deepEqual(events, ['unavailable', 'recovered']);
});

test('catalog reads carry the page signal and preserve HTTP errors for the retry view', async t => {
  const controller = new AbortController();
  const request = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.signal, controller.signal);
    assert.equal(options.cache, 'no-store');
    assert.equal(options.method, undefined);
    return url === '/api/projects' ? Response.json({projects: []})
      : new Response('missing', {status: 404});
  });
  assert.deepEqual(await readProject(null, controller.signal), {projects: []});
  await assert.rejects(readProject(project, controller.signal), {status: 404});
  assert.equal(request.mock.calls[1].arguments[0], '/api/projects/' + project);
});
