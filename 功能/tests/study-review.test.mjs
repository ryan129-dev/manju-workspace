import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewCatalog,reviewBrief} from '../web/study-review.js';
import {studies} from '../web/fight-cases.js';
import {lessons} from '../web/experience-notes.js';

const video = (projectId, id, record) => ({projectId, id, title:id, projectName:projectId, record});
const original = {kind:'generated', prompt:'TEST-RAW-PROMPT', taskId:'TEST-RECEIPT'};
const edit = (videoId, projectId) => ({kind:'edited', sources:[{videoId,projectId}]});

test('separate classroom timing from source material, including text-only cases', () => {
  const items = reviewCatalog();
  for (const item of studies) {
    const first = items.get('case-'+item.id);
    const {task} = reviewBrief(first);
    assert.ok(task.includes(item.question));
    assert.ok(task.includes('仅属原创练习'));
    assert.ok(!task.includes(item.example.script));
    assert.equal(task.includes('本例没有附图'),!item.pages.length);
  }
});

test('trace shared footage through different projects and multiple edits without copying records', () => {
  const inputs = [video('main','raw',original),video('other','cut',edit('raw','main')),
    video('other','edit',edit('cut')),video('main','mix',edit('raw')),video('other','raw',original)];
  const items = reviewCatalog(inputs);
  const first = items.get('video-other/edit');
  const {warnings,task} = reviewBrief(first,items.get('video-main/mix'),'动作与打斗','退步看清楚了吗？');
  assert.equal(warnings.length,1);
  assert.match(task,/共同来源/);
  assert.match(task,/动作与打斗.*退步看清楚了吗/);
  assert.doesNotMatch(task,/TEST-RAW|TEST-RECEIPT/);
  assert.deepEqual(reviewBrief(first,items.get('video-other/raw')).warnings,[]);
  assert.throws(()=>reviewBrief(first,first));
});

test('missing records, incomplete edits and drafts prompt verification even when a draft contains text', () => {
  const items = reviewCatalog([video('main','a',edit('unknown')),video('main','b',{...original,kind:'draft'}),
    video('main','c',{kind:'missing'}),video('main','d',edit('b'))]);
  for (const id of ['a','b','c','d']) {
    const {task} = reviewBrief(items.get('video-main/'+id));
    assert.match(task,/待核对/);
    assert.doesNotMatch(task,/TEST-RAW|TEST-RECEIPT/);
  }
});

test('lesson offsets and project timestamps stay separate, overlapping material is identified', () => {
  const lesson = lessons.find(n=>n.id==='stakes');
  const {project,video:id} = lesson.clips[0];
  const items = reviewCatalog([{...video(project,id,original),favorite:true,reviewPoints:[{start:41,text:'TEST-NOTE'}]}]);
  const sample = items.get('video-'+project+'/'+id);
  const {task} = reviewBrief(items.get('lesson-stakes'),sample);
  assert.match(task,/30–42 秒/);
  assert.match(task,/相对各片段起点/);
  assert.match(task,/复核点位于 41 秒/);
  assert.match(task,/包含相同视频/);
  assert.match(task,/共同来源/);
  assert.doesNotMatch(task,/TEST-NOTE/);
  assert.equal(sample.group,'已收藏视频');
});

test('the paired review names both original takes and preserves the two action timelines', () => {
  const lesson = lessons.find(n=>n.id==='yinfa');
  const sources = lesson.clips.map(c=>video(c.project,c.video,original));
  const item = reviewCatalog(sources).get('lesson-yinfa');
  const {task,warnings} = reviewBrief(item);
  assert.deepEqual(warnings,[]);
  assert.equal(item.ids.size,2);
  assert.match(task,/发令（A 15–19.25 秒，B 11.75–16 秒）/);
  assert.match(task,/白凤落地（A 17.75–21.25 秒，B 15.75–19.25 秒）/);
  assert.match(task,/石怪倒地（A 28.75–31.25 秒，B 25.25–27.75 秒）/);
  assert.doesNotMatch(task,/TEST-RAW|TEST-RECEIPT/);
});
