import { readFile, readdir, stat, access, writeFile, mkdir, rename } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const LIST = 'https://channels.weixin.qq.com/platform/post/list';
const DOC = "document.querySelector('iframe')?.contentDocument";
const DATE = /\d{4}年\d+月\d+日 \d{2}:\d{2}/g;
const MUTE = `for(const d of [document,...[...document.querySelectorAll('iframe')].map(f=>f.contentDocument)].filter(Boolean)){
 const mute=()=>d.querySelectorAll('video,audio').forEach(v=>{v.muted=true;v.defaultMuted=true;v.volume=0});mute();
 const p=d.defaultView.HTMLMediaElement.prototype;
 if(!p.__egoMuted){p.__egoMuted=true;const play=p.play;p.play=function(){this.muted=true;this.volume=0;return play.apply(this,arguments)};
 new d.defaultView.MutationObserver(mute).observe(d,{childList:true,subtree:true});d.addEventListener('play',mute,true);}}
`;

function sourceKey(value) {
 const m = /^([\w-]{11})(?:\?t=(\d+))?$/.exec(value);
 if (!m) throw new Error('invalid source_id (expected YouTube id with optional ?t=seconds)');
 return `${m[1]}?t=${Number(m[2] || 0)}`;
}
export function sourceMatches(text, sourceId) {
 const first = text.match(/https?:\/\/(?:youtu\.be\/|(?:www\.)?youtube\.com\/(?:watch\?|shorts\/))[^\s<>"']+/)?.[0];
 if (!first) return false;
 try {
  const u = new URL(first); const id = u.hostname === 'youtu.be' ? u.pathname.slice(1) : u.pathname.startsWith('/shorts/') ? u.pathname.split('/')[2] : u.searchParams.get('v');
  const t = u.searchParams.get('t') || '0';
  return /^\d+$/.test(t) && `${id}?t=${Number(t)}` === sourceKey(sourceId);
 } catch { return false; }
}
export function parseMetadata(meta) {
 for (const k of ['source_id','short_title','description']) if (typeof meta[k] !== 'string' || !meta[k].trim()) throw new Error(`metadata.json missing ${k}`);
 sourceKey(meta.source_id);
 if ([...meta.short_title].length > 16) throw new Error('short_title > 16 chars');
 if (meta.collection != null && (typeof meta.collection !== 'string' || !meta.collection.trim())) throw new Error('invalid collection');
 if (!sourceMatches(meta.description, meta.source_id)) throw new Error('description first YouTube URL must match source_id');
 return meta;
}
async function exists(p) { try { await access(p); return true; } catch (e) { if (e.code === 'ENOENT') return false; throw e; } }
const channelsReceipt = topic => path.join(topic, 'publications', 'wechat_channels.json');
async function checkChannelsReceipt(topic) {
 const receipt = channelsReceipt(topic);
 if (await exists(receipt)) throw new Error('视频号已有投递记录，请核对原稿：' + receipt);
 const legacy = path.join(topic, 'published.json');
 if (await exists(legacy)) {
  const old = JSON.parse(await readFile(legacy, 'utf8'));
  if (!old.platform || old.platform === 'wechat_channels') throw new Error('核对视频号历史投递记录：' + legacy);
 }
}

export async function readTopic(topic) {
 if (!path.isAbsolute(topic)) throw new Error('topicAbsolutePath must be absolute');
 await checkChannelsReceipt(topic);
 const meta = parseMetadata(JSON.parse(await readFile(path.join(topic,'metadata.json'),'utf8')));
 const videos = (await readdir(topic)).filter(n=>n.endsWith('-vertical.mp4'));
 if (videos.length !== 1) throw new Error('need exactly one *-vertical.mp4');
 const video = path.join(topic,videos[0]), cover = path.join(topic,'cover.jpg');
 const reportPath = path.join(topic,'validation/validation.json');
 const report = JSON.parse(await readFile(reportPath,'utf8'));
 if (!Array.isArray(report.errors) || report.errors.length || !(report.source_duration > 0) || !(report.cue_count > 0) || !Array.isArray(report.frames) || report.frames.length < 2) throw new Error('validation report incomplete or failed');
 if (Math.abs(report.output_durations?.[videos[0]] - report.source_duration) > .5 || !Number.isFinite(report.output_durations?.[videos[0]])) throw new Error('validation does not cover video');
 const files = [video,cover];
 for (const frame of report.frames) {
  if (!frame.source_frame || !frame.output_frames?.length) throw new Error('missing validation frames');
  for (const f of [frame.source_frame,...frame.output_frames]) {
   // validate.py stores paths relative to the workspace, not to validation/.
   files.push(path.isAbsolute(f) ? f : path.resolve(path.dirname(topic),f));
  }
 }
 for (const f of files) { const s = await stat(f); if (!s.isFile() || !s.size) throw new Error(`missing/empty file: ${f}`); }
 if ((await stat(video)).mtimeMs > (await stat(reportPath)).mtimeMs) throw new Error('validation predates video; rerun validate.py');
 return { meta, video, cover, sourceDuration: report.source_duration };
}
function publishedTime(snapshot, sourceId) {
 const lines = String(snapshot).split('\n');
 for (let i=0;i<lines.length;i++) if (sourceMatches(lines[i],sourceId)) {
  const time = lines.slice(i+1,i+4).join('\n').match(DATE)?.[0]; if (time) return time;
 }
 return null;
}

// Only inspect status text on the matching card, after the description and timestamp.
function listingStatus(card, when) {
 const lines = card.split('\n').map(line => line.trim());
 const dateLine = lines.findIndex(line => line.includes(when));
 if (dateLine < 0) return 'submitted';
 const details = lines.slice(dateLine + 1);
 if (details.some(s => /审核未通过|审核不通过|审核失败/.test(s))) return 'rejected';
 if (details.some(s => /审核中|审核通过后/.test(s))) return 'reviewing';
 if (details.some(s => /转码中/.test(s))) return 'processing';
 if (details.includes('仅自己可见')) return 'private';
 if (details.includes('公开') || details.includes('已公开')) return 'published';
 return 'submitted';
}

// Caller owns the TaskSpace lifecycle. No globals from ego's runner are assumed.
export async function publishTopic(task, topicAbsolutePath, { resumeForm = false, keepCurrentCover = false, account = null } = {}) {
 if (keepCurrentCover && !resumeForm) throw new Error('keepCurrentCover requires resumeForm');
 const { meta, video, cover, sourceDuration } = await readTopic(topicAbsolutePath);
 const page = task.page('p1');
 const audit = [];
 const js = body => page.evaluate(`(async()=>{${MUTE}const d=${DOC};const visible=e=>{if(!e)return false;const r=e.getBoundingClientRect();const s=e.ownerDocument.defaultView.getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'};${body}})()`);
 const wait = async (body,timeout=60000) => {
  const deadline=Date.now()+timeout;
  while(Date.now()<deadline) {
   // A function-valued string is truthy in Ego; pass an invoked expression.
   try { return await page.waitForFunction(`(()=>{${MUTE}const d=${DOC};if(!d)return false;const visible=e=>{if(!e)return false;const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&e.ownerDocument.defaultView.getComputedStyle(e).visibility!=='hidden'};${body}})()`,undefined,{timeout:Math.max(1,deadline-Date.now())}); }
   catch(error) {
    // Re-observe only this known bootstrap error, within the original deadline.
    if(Date.now()>=deadline||!/此报错可以忽略，iframe主动中断主应用代码在子应用运行/.test(String(error))) throw error;
    await new Promise(resolve=>setTimeout(resolve,Math.min(1000,Math.max(1,deadline-Date.now()))));
   }
  }
  throw new Error('page condition did not become ready before timeout');
 };
 const scan = async (navigate=true) => {
  if(navigate) await page.goto(LIST);
  const seen = new Set();
  for(let n=0;n<1000;n++) {
   await wait("return /\\d{4}年\\d+月\\d+日 \\d{2}:\\d{2}/.test(d.body.innerText)||/暂无.*(?:视频|内容|作品)/.test(d.body.innerText)");
   // Ego snapshots truncate long descriptions, even with full_page. Only the
   // complete iframe DOM text is authoritative for source identity and dates.
   await page.snapshot({scope:'full_page'}); // Ground pagination controls only.
   const text = await js('return d.body.innerText');
   const dates = text.match(DATE) || [];
   const signature = dates.join('|');
   if(seen.has(signature)) throw new Error('list pagination repeated; cannot safely deduplicate');
   seen.add(signature);
   audit.push({event:'list_page',page:n+1,dates});
   const when = publishedTime(text,meta.source_id);
   if(when) {
    const cards = await js("return [...d.querySelectorAll('.post-feed-item')].map(e=>e.innerText)");
    const card = cards.find(text => publishedTime(text,meta.source_id) === when) || '';
    return {when,status:listingStatus(card,when)};
   }
   if(text.split('\n').some(line=>sourceMatches(line,meta.source_id))) throw new Error('source found but publication time missing; stop');
   const next = await js(`const ns=[...d.querySelectorAll('button,a,li,span')].filter(e=>e.textContent.trim()==='下一页'&&visible(e));const e=ns.find(e=>!e.querySelector('*')||e.tagName==='BUTTON');if(!e||e.disabled||e.getAttribute('aria-disabled')==='true'||e.closest('.disabled,.ant-pagination-disabled'))return false;e.setAttribute('data-ego-next','1');return true`);
   if(!next) return null;
   await page.click('[data-ego-next="1"]',{label:'inspect next published page'});
   await wait(`return (d.body.innerText.match(/\\d{4}年\\d+月\\d+日 \\d{2}:\\d{2}/g)||[]).join('|')!==${JSON.stringify(signature)}&&/\\d{4}年/.test(d.body.innerText)`);
  }
  throw new Error('list exceeded safety bound; no publish');
 };
 if (!resumeForm) {
  const existing = await scan();
  if(existing) throw new Error(`${meta.source_id} already listed at ${existing.when}`);
  console.log('查重完成：未发现本集');
  await page.goto('https://channels.weixin.qq.com/platform/post/create');
  await page.snapshot();
  await wait("const a=[...d.querySelectorAll('input[type=file]')].filter(i=>/video|mp4/.test(i.accept)&&i.closest('.ant-upload-btn'));if(a.length!==1||!d.querySelector('.input-editor')||![...d.querySelectorAll('input')].some(i=>/短标题/.test(i.placeholder||'')))return false;a[0].setAttribute('data-ego-upload','video');return true");
  await page.setInputFiles('[data-ego-upload="video"]',[video]);
  console.log('文件已交给浏览器，等待平台上传');
 } else {
  if (!(await page.url()).includes('/post/create')) throw new Error('resumeForm requires the current upload page');
  await wait(`return [...d.querySelectorAll('video')].some(v=>v.readyState>=2&&Math.abs(v.duration-${sourceDuration})<0.5)`);
  console.log('继续当前已选择文件的表单，不重复上传');
 }
 await wait("return !!d.querySelector('.input-editor')&&[...d.querySelectorAll('input')].some(i=>/短标题/.test(i.placeholder||''))");
 await js(`const e=d.querySelector('.input-editor'),s=[...d.querySelectorAll('input')].find(i=>/短标题/.test(i.placeholder||''));e.focus();const r=d.createRange();r.selectNodeContents(e);const selection=d.getSelection();selection.removeAllRanges();selection.addRange(r);d.execCommand('insertText',false,${JSON.stringify(meta.description)});e.dispatchEvent(new d.defaultView.Event('input',{bubbles:true}));Object.getOwnPropertyDescriptor(d.defaultView.HTMLInputElement.prototype,'value').set.call(s,${JSON.stringify(meta.short_title)});s.dispatchEvent(new d.defaultView.Event('input',{bubbles:true}));return true`);
 await wait(`return d.querySelector('.input-editor')?.innerText.trim()===${JSON.stringify(meta.description.trim())}&&[...d.querySelectorAll('input')].find(i=>/短标题/.test(i.placeholder||''))?.value===${JSON.stringify(meta.short_title)}`);
 if(meta.collection) {
  await js(`const b=d.querySelector('.post-album-display');if(!b)throw Error('collection selector missing');if(b.innerText.trim()!==${JSON.stringify(meta.collection)}&&!visible(d.querySelector('.post-album-wrap .filter-wrap')))b.click();return true`);
  await wait(`const name=${JSON.stringify(meta.collection)};const box=d.querySelector('.post-album-display');if(box?.innerText.trim()===name)return true;const o=[...d.querySelectorAll('.post-album-wrap .option-item')].find(o=>o.querySelector('.name')?.textContent.trim()===name&&visible(o));if(o)o.click();else{const w=d.querySelector('.post-album-wrap .option-list-wrap');if(w){w.scrollTop=w.scrollHeight;w.dispatchEvent(new d.defaultView.Event('scroll',{bubbles:true}))}}return false`);
 }
 await wait("return !d.body.innerText.includes('取消上传')&&d.querySelector('video')?.readyState>=2&&[...d.querySelectorAll('*')].some(e=>!e.childElementCount&&e.textContent.trim()==='编辑'&&visible(e))",3600000);
 console.log('上传真正完成');
 const expectedCover=(await readFile(cover)).toString('base64');
 if (!keepCurrentCover) {
 await wait("const w=d.querySelector('.single-cover-uploader-wrap');if(visible(w))return true;const e=[...d.querySelectorAll('*')].find(e=>!e.childElementCount&&e.textContent.trim()==='编辑'&&visible(e));if(e)e.click();return false",180000);
 await page.snapshot();
 await js("const w=d.querySelector('.single-cover-uploader-wrap');const a=[...w.querySelectorAll('input[type=file]')];if(a.length!==1)throw Error('cover input missing/ambiguous');a[0].setAttribute('data-ego-upload','cover');return true");
 await page.setInputFiles('[data-ego-upload="cover"]',[cover]);
 const matchesCover = async ({base64,selector})=>{
  const d=document.querySelector('iframe').contentDocument;
  const i=[...d.querySelectorAll(selector)].find(i=>i.offsetParent&&i.complete&&i.naturalWidth>0);
  if(!i)return false;
  const expected=await createImageBitmap(new Blob([Uint8Array.from(atob(base64),c=>c.charCodeAt(0))],{type:'image/jpeg'}));
  const canvas=new OffscreenCanvas(64,64),x=canvas.getContext('2d');
  // Antialias the thumbnail comparison so textured covers survive the site's resampling.
  x.imageSmoothingQuality='high';
  x.drawImage(i,0,0,64,64);const a=x.getImageData(0,0,64,64).data;
  x.clearRect(0,0,64,64);x.drawImage(expected,0,0,64,64);const b=x.getImageData(0,0,64,64).data;expected.close();
  let diff=0;for(let k=0;k<a.length;k+=4)for(let j=0;j<3;j++)diff+=Math.abs(a[k+j]-b[k+j]);
  return diff/(4096*3)<=12;
 };
 await page.waitForFunction(matchesCover,{base64:expectedCover,selector:'.single-cover-uploader-wrap .finish-wrap img'},{timeout:90000,polling:500});
 // The native picker can resample the image. Pass the verified source bitmap to
 // the editor's change handler so the 3:4 design retains its exact proportions.
 await page.evaluate(async base64 => {
  const d=document.querySelector('iframe').contentDocument;
  const w=d.querySelector('.single-cover-uploader-wrap');
  if(typeof w?.__vue__?.$emit!=='function') throw Error('cover component unavailable');
  const src=await createImageBitmap(new Blob([Uint8Array.from(atob(base64),c=>c.charCodeAt(0))],{type:'image/jpeg'}));
  const c=d.createElement('canvas'); c.width=src.width; c.height=src.height;
  c.getContext('2d').drawImage(src,0,0); src.close(); w.__vue__.$emit('change',c);
 },expectedCover);
 await page.waitForFunction(matchesCover,{base64:expectedCover,selector:'.edit-cover-dialog .preview-image'},{timeout:90000,polling:500});
 const coverDialog=await page.snapshot({scope:'full_page'});
 const confirm=coverDialog.match(/button \[ref=(\d+)[^\n]*\n +text "确认"/)?.[1];
 if(!confirm) throw Error('cover confirmation control unavailable');
 await page.click('@'+confirm,{label:'confirm the verified custom cover'});
 }
 await wait("return [...d.querySelectorAll('.cover-preview-wrap img')].some(i=>visible(i)&&i.src.includes('stodownload')&&i.complete&&i.naturalWidth>0)",60000);
 const compareCover = async expectedBase64 => {
  const d=document.querySelector('iframe').contentDocument;
  const i=[...d.querySelectorAll('.cover-preview-wrap img')].find(i=>i.offsetParent&&i.src.includes('stodownload'));
  if(!i||!i.complete||!i.naturalWidth)return false;
  const remote=await createImageBitmap(await(await fetch(i.src)).blob());
  const bytes=Uint8Array.from(atob(expectedBase64),c=>c.charCodeAt(0));
  const expected=await createImageBitmap(new Blob([bytes],{type:'image/jpeg'}));
  const pixels=bitmap=>{const canvas=new OffscreenCanvas(64,64),x=canvas.getContext('2d');x.imageSmoothingQuality='high';x.drawImage(bitmap,0,0,64,64);return x.getImageData(0,0,64,64).data};
  const actual=pixels(remote),target=pixels(expected);let difference=0,rgb=[0,0,0];
  for(let k=0;k<actual.length;k+=4)for(let j=0;j<3;j++){rgb[j]+=actual[k+j]/4096;difference+=Math.abs(actual[k+j]-target[k+j])}
  remote.close();expected.close();
  const meanAbsoluteError=difference/(4096*3);
  if(Math.max(...rgb)<15||meanAbsoluteError>12)return false;
  return {url:i.src,rgb,meanAbsoluteError};
 };
 await page.waitForFunction(compareCover,expectedCover,{timeout:60000,polling:1000});
 const preview=await page.evaluate(compareCover,expectedCover);
 if(!preview)throw Error('cover preview changed after verification');
 console.log('封面确认：远端预览与本地设计图匹配');
 audit.push({event:'cover_verified',rgb:preview.rgb,meanAbsoluteError:preview.meanAbsoluteError});
 await wait("const b=[...d.querySelectorAll('button')].find(b=>b.innerText.trim()==='发表'&&visible(b));return !!b&&!b.disabled&&!d.body.innerText.includes('取消上传')&&d.querySelector('video')?.readyState>=2");
 const originalUnchecked = await js(`const label=[...d.querySelectorAll('*')].find(e=>!e.childElementCount&&e.textContent.trim()==='声明原创'&&visible(e));if(!label)throw Error('cannot locate original declaration');let node=label;for(let depth=0;node&&depth<6;depth++,node=node.parentElement){const input=node.matches('input[type=checkbox],[role=checkbox]')?node:node.querySelector('input[type=checkbox],[role=checkbox]');if(input){if(input.checked||input.getAttribute('aria-checked')==='true'||input.classList.contains('ant-checkbox-checked'))throw Error('声明原创 is checked; stop');return true}}throw Error('cannot verify 声明原创 checkbox')`);
 audit.push({event:'original_declaration_verified',checked:!originalUnchecked});
 await checkChannelsReceipt(topicAbsolutePath);
 const receipt = channelsReceipt(topicAbsolutePath);
 await mkdir(path.dirname(receipt), {recursive:true});
 const base = {source_id:meta.source_id, platform:'wechat_channels', account:account ?? meta.account ?? null,
  video:path.basename(video), title:meta.short_title, management_url:LIST};
 await writeFile(receipt, JSON.stringify({...base,status:'unknown',checked_at:new Date().toISOString()},null,2)+'\n',{flag:'wx'});
 // Once the native click is attempted every failure is ambiguous. Never retry it.
 try {
  await js("const b=[...d.querySelectorAll('button')].find(b=>b.innerText.trim()==='发表'&&visible(b)&&!b.disabled);if(!b)throw Error('publish button unavailable');b.click();return true");
  await page.waitForFunction("location.href.includes('/post/list')",undefined,{timeout:90000});
  // Reused list cards can briefly retain the preceding post's timestamp.
  try { await page.reload(); }
  catch(error) { if(!/此报错可以忽略，iframe主动中断主应用代码在子应用运行/.test(String(error))) throw error; }
  const listing = await scan(false);
  if(!listing) throw new Error('post not found');
  const out = {...base,browser:'ego-lite',status:listing.status,published_time_display:listing.when,checked_at:new Date().toISOString(),custom_cover:true,original_declared:false,audit};
  await writeFile(receipt+'.tmp',JSON.stringify(out,null,2)+'\n');
  await rename(receipt+'.tmp',receipt);
  console.log('发表核验完成：列表已确认本集及时间');
  return {...out,coverPreview:preview};
 } catch(error) {
  console.error('发表后核验未完成：'+String(error?.message||error).slice(0,180));
  throw new Error('可能已发表，先查列表，勿重复提交');
 }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href && process.argv.includes('--self-test')) {
 const {default:assert} = await import('node:assert/strict');
 const id='ZBTegd8DUZM';
 assert(sourceMatches(`https://youtu.be/${id}?t=123`,`${id}?t=123`));
 assert(!sourceMatches(`https://youtu.be/${id}?t=12`,`${id}?t=123`));
 assert(!sourceMatches(`https://youtu.be/${id}?t=12 https://youtu.be/${id}?t=123`,`${id}?t=123`));
 assert(sourceMatches(`https://www.youtube.com/watch?v=${id}&t=123`,`${id}?t=123`));
 assert(sourceMatches(`https://youtu.be/${id}`,`${id}?t=0`));
 assert(sourceMatches(`https://youtu.be/${id}?t=0`,id));
 assert(!sourceMatches(`https://youtu.be/${id}?t=123`,id));
 assert(!sourceMatches(`plain ${id}`,id));
 const meta={source_id:`${id}?t=123`,short_title:'测试',description:`原片 https://youtu.be/${id}?t=123`,collection:'测试合集'};
 assert.equal(parseMetadata(meta).collection,'测试合集');
 assert.throws(()=>parseMetadata({...meta,short_title:'字'.repeat(17)}));
 assert.throws(()=>parseMetadata({...meta,source_id:''}));
 assert.throws(()=>parseMetadata({...meta,description:`https://youtu.be/${id}?t=12`}));
 assert.equal(publishedTime(`text https://youtu.be/${id}?t=123\ntext 2026年11月18日 12:34`,meta.source_id),'2026年11月18日 12:34');
 const longDOMText = `描述${'长'.repeat(1200)} https://youtu.be/${id}?t=123 https://youtu.be/${id}?t=456\n2026年11月18日 12:34`;
 assert.equal(publishedTime(longDOMText,meta.source_id),'2026年11月18日 12:34');
 assert.equal(publishedTime(longDOMText,`${id}?t=456`),null);
 assert.equal(sourceMatches(longDOMText.slice(0,100)+'...',meta.source_id),false);
 const when = '2026年11月18日 12:34';
 for (const [label, expected] of [['审核中','reviewing'], ['转码中','processing'], ['审核不通过','rejected'],
  ['已公开','published'], ['仅自己可见','private'], ['分享','submitted']]) {
  assert.equal(listingStatus('已公开\n'+when+'\n'+label, when), expected);
 }
 const {mkdtemp, rm} = await import('node:fs/promises');
 const {tmpdir} = await import('node:os');
 const topic = await mkdtemp(path.join(tmpdir(),'channels-receipt-'));
 try {
  await mkdir(path.join(topic,'publications'));
  await writeFile(path.join(topic,'publications','bilibili.json'),'{"status":"published"}');
  await checkChannelsReceipt(topic);
  await writeFile(channelsReceipt(topic),'{"status":"unknown"}');
  await assert.rejects(checkChannelsReceipt(topic), /已有投递记录/);
  await rm(channelsReceipt(topic));
  await writeFile(path.join(topic,'published.json'),'{"platform":"wechat_channels","status":"published"}');
  await assert.rejects(checkChannelsReceipt(topic), /历史投递记录/);
 } finally { await rm(topic,{recursive:true,force:true}); }
 console.log('self-test ok (source identity, first-link ordering, metadata, list status, old and per-platform receipts; no browser)');
}
