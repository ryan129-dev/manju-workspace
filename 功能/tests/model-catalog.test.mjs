import test from 'node:test';
import assert from 'node:assert/strict';
import {catalog, methods, referenceType, samplesFor, searchModels, seconds, modelKey} from '../web/model-catalog.js';
import {capabilityRows} from '../web/model-specs.js';
import {evidence} from '../web/model-evidence.js';

const picture={assetId:'image-2'};
const clip={resourceId:'video-douyin-1234'};
function example(model,provider,mode,refs,kind='generated') {
  return {projectId:'main',projectName:'自有项目',id:'video',title:'试片',record:{model,provider,mode,refs,kind}};
}

test('an image, a clip, a mixed reference and an unidentified asset are distinct',()=>{
  const ref=refs=>referenceType({mode:'reference',refs});
  assert.equal(ref([picture]),'images');
  assert.equal(ref([clip]),'video');
  assert.equal(ref([picture,clip]),'mixed');
  assert.equal(ref([{resourceId:'not-specified'}]),'');
  assert.equal(ref([]),'');
  assert.equal(referenceType({mode:'first_frame',refs:[picture]}),'first');
  assert.equal(referenceType({mode:'text'}),'text');
});

test('a local sample must match both model and requested mode',()=>{
  const raw=[
    example('happywan','GlobalRouter','reference',[picture,picture,picture,clip]),
    example('happywan','GlobalRouter','reference',[clip]),
    example('video_happywan','Flova','first_frame',[picture]),
    example('video_happywan','Flova','reference',[picture,clip],'draft'),
    example('happywan','GlobalRouter','reference',[picture,clip],'edited'),
    example('happywan','GlobalRouter','reference',[picture,clip],'local'),
  ];
  const items=catalog(raw,[{model:'gr:happywan',text:'配乐'}]);
  const filter={type:'video',task:'mixed',used:true};
  const matches=searchModels(items,filter);
  assert.deepEqual(matches.map(m=>m.key),['gr:happywan']);
  assert.equal(searchModels(items,{...filter,platform:'flova'}).length,0);
  assert.equal(searchModels(items,{...filter,used:false,platform:'flova',query:'HappyWan'}).length,2);
  assert.equal(matches[0].samples.length,2);
  assert.equal(samplesFor(matches[0],'mixed').length,1);
  assert.equal(samplesFor(matches[0],'mixed')[0].images,3);
  assert.equal(samplesFor(matches[0],'mixed')[0].videos,1);
  assert.equal(searchModels(items,{query:'配乐'}).some(m=>m.key==='flova:video_happywan'),false);
  assert.equal(modelKey({model:'happywan',provider:'unknown'}),'');
  assert.equal(modelKey({model:'doubao-seedance-2.5',provider:'doubao'}),'gr:doubao-seedance-2.5');
  assert.equal(searchModels(items,{query:'sd2.5'}).some(m=>m.key==='flova:video_seedance_2_5'),true);
});

test('catalog keys and mode-specific values are valid and cannot conflate types',()=>{
  const items=catalog([],[]);
  assert.equal(new Set(items.map(m=>m.key)).size,items.length);
  assert.ok(items.length>=73);
  for(const m of items) {
    assert.match(m.key,/^(gr|local|flova):[\w.-]+$/);
    if (m.platform!=='flova') continue;
    for(const c of m.spec.capabilities) {
      assert.ok(methods[c.capability]);
      assert.doesNotMatch(JSON.stringify(capabilityRows(c)),/undefined|NaN|null/);
    }
  }
  assert.equal(items.find(m=>m.id==='video_vidu_q4').supported.has('mixed'),false);
  assert.equal(items.find(m=>m.id==='video_seedance_2_5_draft').supported.has('extend'),false);
  assert.deepEqual(searchModels(items,{type:'music'}).map(m=>m.name),['Mureka','Suno']);
});

test('directory durations and actual billable durations stay separate',()=>{
  assert.equal(seconds([5,8]),'5、8 秒');
  assert.equal(seconds([-1,2,3,4,4,6]),'2–4、6 秒');
  assert.equal(seconds(null),'');
  const all=Object.values(evidence);
  assert.equal(all.length,27);
  assert.equal(all.filter(e=>e.cost!=null).length,17);
  const v4=all.find(e=>e.billedSeconds===70);
  assert.equal(v4.inputSeconds+v4.outputSeconds,70);
  assert.equal(v4.cost,16.8);
  assert.equal(all.find(e=>e.cost===17.60626).height,432);
  assert.doesNotMatch(JSON.stringify(evidence),/https?:|Bearer |\/Users\//);
});
