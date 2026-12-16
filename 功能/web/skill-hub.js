// Stable task URLs are independent of installation names and library order.
const pages = new Map([
  ['original', ['original', 'wancai-film', '写新片']],
  ['wancai-clash', ['original', 'wancai-clash', '动作专项']],
  ['wancai-film', ['original', 'wancai-film', '雾林案例']],
  ['director', ['director', 'guoman-fight', '剧本与分镜']],
  ['short-drama-storyboard', ['director', 'short-drama-storyboard', '按项目拆镜']],
  ['remix', ['remix', 'moonstage-remix', '借鉴技法']],
  ['rea-video', ['remix', 'rea-video', '成片反拆']],
  ['post', ['post', 'manju-video-toolbox', '视频处理']],
  ['manju-authors', ['experience', 'manju-authors', '作者蒸馏']],
]);
const aliases = new Map([['guoman-fight','director'], ['moonstage-remix','remix'], ['manju-video-toolbox','post']]);
const titles = {original:'原创', director:'编导', remix:'复刻', post:'后期', experience:'作者蒸馏'};
const projectPages = new Set(['director','short-drama-storyboard','remix','rea-video','post']);
export const isProjectId = value => /^(main|p-[a-f0-9]{20})$/.test(value);

export function projectForSkill(page, subject) {
  return projectPages.has(page?.key) && isProjectId(subject) ? subject : undefined;
}

// Only project destinations inherit an ID. A study or artist slug occupies the
// same position in legacy URLs and must not become a project selection.
export function projectSkillHref(href, project) {
  const key = href.match(/^#skills\/([^/]+)$/)?.[1];
  return projectPages.has(key) && isProjectId(project) ? href + '/' + project : href;
}

export function skillPage(slug) {
  const key = aliases.get(slug) || slug || 'original';
  const row = pages.get(key);
  if (!row) return null;
  const [group, id, label] = row;
  return {key, group, id, label, title:titles[group]};
}

export function sections(page, available) {
  const result = [];
  for (const [key, [group, id, name]] of pages) {
    if (group === page.group && (key === page.key || available.has(id))) {
      result.push([name, '#skills/' + key, key === page.key]);
    }
  }
  if (page.group === 'director') result.push(['打戏研习册 ↗','#experience/fights']);
  if (page.key === 'short-drama-storyboard' && available.has('rea-video')) result.push(['成片反拆 ↗','#skills/rea-video']);
  if (page.key === 'rea-video' && available.has('short-drama-storyboard')) result.push(['按项目拆镜 ↗','#skills/short-drama-storyboard']);
  if (page.group === 'remix') result.push(['保留原表演','#remix'],['复刻经验 ↗','#remix/lessons']);
  if (page.group === 'experience') return [['‹ 创作经验','#experience'], ['借鉴技法 ↗','#skills/remix']];
  if (page.group === 'post') return available.has('rea-video') ? [['成片反拆 ↗','#skills/rea-video']] : [];
  return result;
}

export const techniques = ['运镜','打斗','特效'];

// All three workspaces compose text locally. None authorizes a job or uploads.
export function briefText(key, draft) {
  const idea = draft?.idea?.trim();
  if (!idea) return '';
  if (draft.seconds != null && draft.seconds !== '' && !(Number.isFinite(+draft.seconds) && +draft.seconds > 0)) return '';
  const settings = [draft.seconds && draft.seconds + ' 秒', draft.ratio].filter(Boolean).join('，');
  const timing = settings ? '成片要求为' + settings + '。' : '';
  let job;
  if (key === 'original') {
    job = [
      '$wancai-film 根据下方创意写一条可直接使用的原创视频提示词。' + timing,
      draft.action ? '结合 $wancai-clash 设计交锋和特效，融入同一份稿。' : '',
      '按人物选择、可见后果和声画衔接设计镜头。'
    ];
  } else if (key === 'director') {
    const what = new Map([['both','写剧本并按剧情拆分镜。'], ['story','只写剧本，不附分镜。'],
      ['boards','只拆分镜，保留原稿的角色、情节、对白与结局。']]).get(draft.format);
    if (!what) return '';
    job = ['$guoman-fight ' + what + timing,
      draft.action ? '按国漫打戏设计，交代双方目的与每一回合造成的变化。' : '沿用题材和人物设定，按需要选择拍法。'];
  } else if (key === 'remix') {
    const selected = techniques.filter(name => draft.borrow?.includes(name));
    if (!selected.length) return '';
    job = [
      '$moonstage-remix 核实参考作品，只借鉴' + selected.join('、') + '。' + timing,
      '用自己的模特和场景，重新设计剧情、表演、构图、镜头顺序、声音与结尾。先给我看动作稿。',
      '参考作品仅用于研究。生成输入仅限自有角色图、独立场景图和新稿，不带原片、无声版、抽帧、原声或原片时码。',
      draft.assets?.trim() ? '本片设定　' + draft.assets.trim() : '优先使用项目已确认的模特和场景，缺图先写原创设定。',
    ];
  } else return '';
  return [...job, '本次只做文字备稿，不上传或提交生成。', '\n' + (key === 'remix' ? '参考作品' : '创作内容') + '　' + idea].filter(Boolean).join('\n');
}
