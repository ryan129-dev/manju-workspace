import assert from 'node:assert/strict';
import test from 'node:test';
import {enhancementOptions, enhancementSession} from '../web/video-enhancements.js';
import {videoSpecs} from '../web/workbench-ui.js';

const source = {id: 'original', width: 720, height: 1280, fps: 23.976, duration: 15.1};
const running = {id: 'run', sourceId: source.id, mode: 'hd', status: 'running'};
const result = {...source, id: 'run', width: 1080, height: 1920};
const done = {...running, status: 'succeeded', resultId: result.id};
const listing = (...jobs) => ({jobs, available: true, hdAvailable: true});
const nextTurn = () => new Promise(resolve => setImmediate(resolve));

// Every fetch is intercepted, including automatic refreshes after user actions.
function setup(t, replies, relatedOnly = false) {
  const controller = new AbortController();
  t.after(() => controller.abort());
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({url, ...options});
    const data = await replies.shift();
    if (!data) throw new Error('Unexpected request to ' + url);
    return {ok: !data.error, json: async () => data};
  });
  const view = {play: t.mock.fn(), add: t.mock.fn(), warn: t.mock.fn(), update: t.mock.fn(), relatedOnly};
  const session = enhancementSession(controller.signal, {id: 'main', videos: [source]}, view);
  return {session, view, calls, controller, state: () => session.state(source)};
}

test('video metadata and enhancement options match the local frame rate and size limits', () => {
  assert.equal(videoSpecs(source), '15.1 秒 · 720 × 1280 · 23.98 fps');
  assert.equal(videoSpecs({}), '');
  assert.deepEqual(enhancementOptions(source), {choices: ['fps60', 'hd', 'hd60'], size: '1080 × 1920'});
  assert.deepEqual(enhancementOptions({width: 854, height: 480, fps: 59.9}),
    {choices: ['hd'], size: '1920 × 1080'});
  assert.deepEqual(enhancementOptions({...result, fps: 60}).choices, []);
  assert.deepEqual(enhancementOptions({}).choices, ['fps60']);
});

test('polling restores the latest attempt per mode, keeps user selection and stops on exit', async t => {
  const queued = {id: 'old-format', sourceId: source.id, status: 'queued'};
  const data = listing(queued, running, {...running, id: 'previous', status: 'failed'});
  const {session, controller, state, calls} = setup(t, [data, data]);
  const timers = new Set();
  t.mock.method(globalThis, 'setTimeout', callback => { timers.add(callback); return callback; });
  t.mock.method(globalThis, 'clearTimeout', callback => timers.delete(callback));
  await session.refresh();
  assert.equal(state().mode, 'hd');
  assert.equal(state().jobs.get('original/hd'), running);
  assert.equal(state().jobs.get('original/fps60'), queued);
  session.select(source, 'hd60');
  assert.equal(timers.size, 1);
  await [...timers][0]();
  assert.equal(state().mode, 'hd60');
  assert.equal(timers.size, 1);
  controller.abort();
  assert.equal(timers.size, 0);
  await session.refresh();
  assert.equal(calls.length, 2);
});

test('one submit per pending mode and a late read cannot undo a cancellation', async t => {
  const late = Promise.withResolvers();
  const submitted = Promise.withResolvers();
  const cancelled = {...running, status: 'cancelled'};
  const {session, state, calls} = setup(t, [listing(), submitted.promise, late.promise,
    {job: cancelled}, listing(cancelled)]);
  await session.refresh();
  const action = session.act(source, 'hd');
  await session.act(source, 'hd');
  assert.equal(calls.length, 2);
  assert.ok(state().pending);
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].url, '/api/projects/main/enhancements');
  const body = JSON.parse(calls[1].body);
  assert.match(body.requestId, /^[a-f0-9-]{36}$/);
  assert.equal(body.sourceId, source.id);
  assert.equal(body.mode, 'hd');
  submitted.resolve({job: running});
  await action;
  assert.equal(state().pending, undefined);
  await session.act(source, 'hd');
  assert.equal(calls[3].url, '/api/projects/main/enhancements/run/cancel');
  late.resolve(listing(running));
  await nextTurn();
  assert.equal(state().jobs.get('original/hd').status, 'cancelled');
  assert.equal(calls.length, 5);
});

test('missing hardware blocks a new enhancement but an active job can still be cancelled', async t => {
  const unavailable = {...listing(running), hdAvailable: false, hdReason: '不可用'};
  const {session, view, calls, state} = setup(t, [unavailable, {error: '取消失败'}, unavailable]);
  await session.refresh();
  assert.equal(view.warn.mock.calls[0].arguments[0], '不可用');
  await session.act(source, 'hd60');
  assert.equal(calls.length, 1);
  assert.equal(state().mode, 'hd');
  await session.act(source, 'hd');
  await nextTurn();
  assert.equal(calls[1].url, '/api/projects/main/enhancements/run/cancel');
  assert.equal(state().error, '取消失败');
});

test('remix loads only its related version once and opens it without another job', async t => {
  const details = {videos: [source, result, {id: 'unrelated'}]};
  const {session, view, calls, state} = setup(t, [listing(done), details, listing(done)], true);
  await session.refresh();
  await session.refresh();
  assert.equal(view.add.mock.callCount(), 1);
  assert.deepEqual(view.add.mock.calls[0].arguments[0], [result]);
  session.select(source, 'hd');
  assert.equal(state().result, result);
  await session.act(source, 'hd');
  assert.equal(view.play.mock.calls[0].arguments[0], result);
  assert.equal(calls.length, 3);
});

test('leaving during a project reload discards late versions and never submits anything', async t => {
  const late = Promise.withResolvers();
  const {session, controller, view, calls} = setup(t, [listing(done), late.promise]);
  const reading = session.refresh();
  await nextTurn();
  assert.equal(calls[1].url, '/api/projects/main');
  const updates = view.update.mock.callCount();
  controller.abort();
  assert.ok(calls.every(call => call.signal.aborted));
  late.resolve({videos: [source, result]});
  await reading;
  await session.act(source, 'hd');
  assert.equal(calls.length, 2);
  assert.equal(view.add.mock.callCount(), 0);
  assert.equal(view.update.mock.callCount(), updates);
});

test('a superseded project response cannot reinsert a missing version', async t => {
  const late = Promise.withResolvers();
  const {session, view, state} = setup(t, [listing(done), late.promise, listing(running)]);
  const reading = session.refresh();
  await nextTurn();
  await session.refresh();
  late.resolve({videos: [source, result]});
  await reading;
  assert.equal(view.add.mock.callCount(), 0);
  assert.equal(state().jobs.get('original/hd'), running);
  assert.equal(state().result, undefined);
});

test('leaving after a submit keeps the write alive and suppresses further polling', async t => {
  const late = Promise.withResolvers();
  const {session, controller, calls, view} = setup(t, [listing(), late.promise]);
  await session.refresh();
  const writing = session.act(source, 'hd');
  const updates = view.update.mock.callCount();
  controller.abort();
  assert.equal(calls[1].signal, undefined);
  late.resolve({job: running});
  await writing;
  assert.equal(view.update.mock.callCount(), updates);
  assert.equal(calls.length, 2);
});
