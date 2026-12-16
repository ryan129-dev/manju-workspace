/* The result owns time and transport. The submitted, silent clip is already trimmed. */
export function compareAtPlayer(panel, player, candidates, signal) {
  const picker = document.createElement('select');
  picker.setAttribute('aria-label','同步对照');
  picker.add(new Option('单独审看当前版本',''));
  for (const item of candidates) picker.add(new Option(item.label,item.url));
  const controls=document.createElement('div');
  controls.className='rx-line rx-compare-controls';
  controls.append(picker);
  const rate=document.createElement('select');
  rate.setAttribute('aria-label','播放速度');
  for (const n of [1,0.5,0.25]) rate.add(new Option(n+'×',n));
  rate.onchange=()=>{player.playbackRate=Number(rate.value);};
  controls.append(rate);
  const dual=document.createElement('div');
  dual.className='rx-dual';
  const shadow=document.createElement('video');
  shadow.muted=true;
  shadow.playsInline=true;
  shadow.preload='metadata';
  const help=document.createElement('p');
  help.className='rx-muted';
  help.hidden=shadow.hidden=true;
  player.before(controls,dual);
  dual.append(player,shadow);
  dual.after(help);
  let frame=0;
  function align(force=false) {
    if(shadow.hidden || !shadow.readyState)return;
    const t=Math.min(shadow.duration,player.currentTime);
    if(force||Math.abs(t-shadow.currentTime)>.09) shadow.currentTime=t;
    shadow.playbackRate=player.playbackRate;
  }
  function play() {
    if(shadow.hidden || player.paused || signal.aborted)return;
    align();
    if(shadow.paused && player.currentTime<shadow.duration)shadow.play().catch(()=>{
      if(!player.paused&&!shadow.hidden)help.textContent='对照播放未启动，请暂停后重试。';
    });
    cancelAnimationFrame(frame);
    function tick(){
      if(player.paused||shadow.hidden||signal.aborted)return;
      align();
      frame=requestAnimationFrame(tick);
    }
    frame=requestAnimationFrame(tick);
  }
  function stop(){
    cancelAnimationFrame(frame);
    shadow.pause();
  }
  picker.onchange=()=>{
    stop();
    shadow.hidden=help.hidden=!picker.value;
    panel.classList.toggle('rx-comparing',!!picker.value);
    if(!picker.value){shadow.removeAttribute('src');shadow.load();return;}
    help.textContent='左侧为当前版本，右侧为静音对照。使用左侧播放器同步定位，剪辑后动作时刻可能变化。';
    shadow.src=picker.value;
    shadow.load();
  };
  shadow.onloadedmetadata=()=>{align(true);play();};
  shadow.onerror=()=>{help.textContent='无法读取对照视频，请检查项目素材。';};
  player.addEventListener('playing',play,{signal});
  player.addEventListener('pause',()=>{stop();align(true);},{signal});
  player.addEventListener('waiting',stop,{signal});
  player.addEventListener('seeking',()=>align(true),{signal});
  player.addEventListener('seeked',()=>{align(true);play();},{signal});
  player.addEventListener('ratechange',()=>align(),{signal});
  signal.addEventListener('abort',stop,{once:true});
}
