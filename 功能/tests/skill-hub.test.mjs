import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {briefText, projectSkillHref, sections, skillPage, techniques} from '../web/skill-hub.js';

const entries = {
  original: ['原创', 'wancai-film'],
  director: ['编导', 'guoman-fight'],
  remix: ['复刻', 'moonstage-remix'],
  post: ['后期', 'manju-video-toolbox'],
};
const draft = {idea:'  雨中寻人  ', seconds:'12.5', ratio:'9:16', format:'both', borrow:[...techniques]};

test('the four workbench links open the intended primary skills', () => {
  const html = readFileSync(new URL('../web/index.html', import.meta.url), 'utf8');
  const links = [...html.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/g)]
    .filter(([,attrs]) => /\bdata-skill=/.test(attrs));
  assert.equal(links.length, 4);
  for (const [key, [title,id]] of Object.entries(entries)) {
    const link = links.find(([,attrs]) => attrs.match(/data-skill=["']([^"']+)/)?.[1] === key);
    assert.ok(link, 'missing workbench link for ' + key);
    const [,attrs,label] = link;
    assert.equal(attrs.match(/href=["']([^"']+)/)?.[1], '#skills/' + key);
    assert.equal(label.replace(/<[^>]*>/g, '').trim(), title);
    const page = skillPage(key);
    assert.deepEqual([page.key,page.group,page.id,page.title], [key,key,id,title]);
  }
  assert.deepEqual(skillPage(), skillPage('original'));
  assert.equal(skillPage('unknown-skill'), null);
});

test('project links retain selected work without capturing study or author slugs', () => {
  const id = 'p-01234567890123456789';
  for (const key of ['director','short-drama-storyboard','remix','rea-video','post']) {
    const base = '#skills/' + key;
    assert.equal(projectSkillHref(base,id), base + '/' + id);
    assert.equal(projectSkillHref(base,'main'), base + '/main');
    for (const slug of ['sea','custom','huaihuai',undefined]) assert.equal(projectSkillHref(base,slug),base);
  }
  for (const href of ['#experience/fights','#skills/wancai-film','#skills/guoman-fight/sea','#remix','#skills/post/main']) {
    assert.equal(projectSkillHref(href,id),href);
  }
});

test('legacy IDs retain their own examples, director desk, tools and author studies', () => {
  for (const [id,group,key = id] of [
    ['wancai-film','original'], ['wancai-clash','original'],
    ['guoman-fight','director','director'], ['short-drama-storyboard','director'],
    ['moonstage-remix','remix','remix'], ['rea-video','remix'],
    ['manju-video-toolbox','post','post'], ['manju-authors','experience'],
  ]) {
    const page = skillPage(id);
    assert.deepEqual([page.id,page.group,page.key], [id,group,key]);
  }
});

test('specialties follow availability and stay separate from manual performance reuse', () => {
  const tools = ['wancai-clash','short-drama-storyboard','rea-video'];
  const links = (key, ids) => new Set(sections(skillPage(key),new Set(ids)).map(([,href]) => href));
  for (const [key,id] of [
    ['original','wancai-clash'], ['director','short-drama-storyboard'], ['remix','rea-video'], ['post','rea-video'],
    ['short-drama-storyboard','rea-video'], ['rea-video','short-drama-storyboard'],
  ]) {
    assert.ok(links(key,tools).has('#skills/' + id));
    assert.ok(!links(key,[]).has('#skills/' + id));
  }
  assert.ok(links('manju-authors',tools).has('#experience'));
  assert.ok(links('director',tools).has('#experience/fights'));
  const remix = sections(skillPage('remix'),new Set(tools));
  assert.ok(remix.some(([,href,current]) => href === '#skills/remix' && current));
  assert.ok(remix.some(([,href,current]) => href === '#remix' && !current));
});

test('briefs respect story, storyboard and action choices', () => {
  const write = (key,opts={}) => briefText(key,{...draft,...opts});
  assert.doesNotMatch(write('original'), /\$wancai-clash/);
  assert.match(write('original',{action:true}), /\$wancai-clash/);
  const story = write('director',{format:'story'});
  const boards = write('director',{format:'boards'});
  assert.match(story, /只写剧本/);
  assert.match(boards, /只拆分镜/);
  assert.match(boards, /保留/);
  assert.match(write('director'), /剧本.*分镜/);
  assert.notEqual(write('director'), story);
  assert.notEqual(write('director',{action:true}), write('director'));
  assert.equal(write('director',{format:'unknown'}), '');
});

test('empty briefs, nonpositive or invalid durations and non-writing pages have no copyable command', () => {
  for (const key of ['original','director','remix']) {
    assert.equal(briefText(key,null), '');
    for (const idea of [null,undefined,' \t\n']) assert.equal(briefText(key,{...draft,idea}), '');
    for (const seconds of [0,'0','-1','Infinity','NaN','12秒']) {
      assert.equal(briefText(key,{...draft,seconds}), '');
    }
    assert.ok(briefText(key,{...draft,seconds:'',ratio:''}));
  }
  for (const key of ['post','manju-authors','unknown']) assert.equal(briefText(key,draft), '');
});

test('all writing commands specify text only, preserve the draft and withhold upload and generation', () => {
  for (const key of ['original','director','remix']) {
    const command = briefText(key,draft);
    assert.ok(command.includes('$' + entries[key][1]));
    assert.ok(command.includes(draft.idea.trim()));
    assert.ok(command.includes(draft.ratio));
    assert.match(command,/12\.5\s*秒/);
    for (const action of ['上传','生成']) assert.match(command,new RegExp('不[^。\\n]*' + action));
  }
});

test('remix accepts only selected techniques and uses independent characters and scenery', () => {
  assert.deepEqual(new Set(techniques), new Set(['运镜','打斗','特效']));
  const compose = (borrow, assets) => briefText('remix',{...draft,borrow,assets});
  assert.equal(compose(), '');
  assert.equal(compose([]), '');
  assert.equal(compose(['照搬表演']), '');
  for (const selected of techniques) {
    const command = compose([selected,'照搬表演'], '黎判与阿砚，书院');
    assert.ok(command.includes('黎判与阿砚，书院'));
    assert.doesNotMatch(command, /照搬表演|@视频1|--preserve-performance/);
    for (const name of techniques) assert.equal(command.includes(name), name === selected);
  }
  const fallback = compose([...techniques], '  ');
  for (const name of techniques) assert.ok(fallback.includes(name));
  assert.match(fallback,/自有|自己的/);
  assert.match(fallback,/角色图|模特/);
  assert.match(fallback,/场景/);
  for (const asset of ['原片','无声版','抽帧','原声','时码']) {
    assert.match(fallback,new RegExp('不[^。\\n]*' + asset));
  }
});
