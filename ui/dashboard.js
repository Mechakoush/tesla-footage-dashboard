const $ = s => document.querySelector(s);
const api = async (url, body) => {
  const r = await fetch(url, body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': TOKEN }, body: JSON.stringify(body) } : {});
  const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || r.statusText); return j;
};
const media = p => '/media?p=' + encodeURIComponent(p);
const thumb = p => '/thumb?p=' + encodeURIComponent(p);      // small cached copy for grids
const toast = (m, ms = 3500) => { const t = $('#toast'); t.textContent = m; t.style.display = 'block'; clearTimeout(toast.h); toast.h = setTimeout(() => t.style.display = 'none', ms); };
const MB = bytes => {
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  if (bytes >= 1e6) return (bytes / 1e6).toFixed(1) + ' MB';
  if (bytes >= 1000) return Math.round(bytes / 1000) + ' KB';
  return bytes + ' B';
};
const segDate = s => new Date(s.replace(/_(\d\d)-(\d\d)-(\d\d)$/, 'T$1:$2:$3'));
const fmtD = d => d.toLocaleString('en-CA', { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
const fmtT = d => d.toLocaleTimeString('en-CA', { hour: 'numeric', minute: '2-digit', second: '2-digit' });
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
$('#libPath').textContent = LIBRARY;
$('#libPath').title = LIBRARY;
const joinPath = (...parts) => parts.join(SEP);
document.addEventListener('click', event => {
  const link = event.target.closest('[data-nav]');
  if (link) document.querySelector('.tab[data-v="' + link.dataset.nav + '"]').click();
});

const REASONS = [
  { key: 'panic',  label: 'Strong impact (Sentry)',  color: '#b00020', t: r => r.startsWith('sentry_panic_accel') },
  { key: 'aeb',    label: 'Emergency braking',       color: '#ff3b30', t: r => r === 'vehicle_auto_emergency_braking' },
  { key: 'handle', label: 'Door handle pulled',      color: '#8e44ad', t: r => r === 'sentry_locked_handle_pulled' },
  { key: 'aware',  label: 'Minor bump (Sentry)',     color: '#ff9500', t: r => r.startsWith('sentry_aware_accel') },
  { key: 'tap',    label: 'Dashcam icon tapped',     color: '#00a39a', t: r => r === 'user_interaction_dashcam_icon_tapped' },
  { key: 'honk',   label: 'Honk',                    color: '#1e6fd9', t: r => r === 'user_interaction_honk' },
  { key: 'object', label: 'Person/object nearby',    color: '#8a8a8a', t: r => r === 'sentry_aware_object_detection' },
  { key: 'other',  label: 'Other',                   color: '#333',    t: () => true },
];
const reasonOf = r => REASONS.find(x => x.t(r || ''));
const force = r => { const m = (r || '').match(/accel_([\d.]+)/); return m ? ` (force ${(+m[1]).toFixed(2)})` : ''; };

// ---------------------------------------------------------------- tabs
document.querySelectorAll('.tab').forEach(t => t.onclick = () => {
  document.querySelectorAll('.tab').forEach(x => { x.classList.toggle('on', x === t); if (x === t) x.setAttribute('aria-current', 'page'); else x.removeAttribute('aria-current'); });
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('on', v.id === t.dataset.v));
  if (t.dataset.v === 'vUsb') { loadUsb(); setTimeout(() => usbMap && usbMap.invalidateSize(), 50); }
  if (t.dataset.v === 'vActivity') pollJobs();
});
$('#refresh').onclick = () => { copyChecks.clear(); loadLib(selLib?.path); usbLoaded = false; if ($('#vUsb').classList.contains('on')) loadUsb(); };

// ---------------------------------------------------------------- delete
async function del(paths, what) {
  const onUsb = paths.some(p => !p.toLowerCase().startsWith(LIBRARY.toLowerCase()));
  const msg = onUsb
    ? `Delete ${what} from the Tesla USB?\n\nThis permanently deletes the selected footage from the drive.`
    : `Delete ${what}?\n\nIt goes to the ${TRASH}, so you can still restore it.`;
  if (!confirm(msg)) return false;
  try { await api('/api/delete', { paths }); copyChecks.clear(); updateImpButtons(); toast(onUsb ? `Deleted ${what}.` : `Moved ${what} to the ${TRASH}.`); return true; }
  catch (e) { alert('Delete failed: ' + e.message); return false; }
}

// ---------------------------------------------------------------- library
let LIB = [], selLib = null;
let libraryRequest = 0, detailRequest = 0;
const bySource = new Map();
const copyChecks = new Map();
$('#librarySearch').oninput = () => drawLibrary(selLib?.path);
const videoPreviews = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    const video = entry.target;
    video.src = video.dataset.src;
    videoPreviews.unobserve(video);
  }
}, { root: $('#libDetail'), rootMargin: '160px' });
async function loadLib(keep) {
  const request = ++libraryRequest;
  if (!LIB.length) $('#libList').innerHTML = '<div class="empty">Scanning…</div>';
  try {
    const result = await api('/api/library?summary=1');
    if (request !== libraryRequest) return;
    LIB = result.events;
  } catch (error) {
    if (request !== libraryRequest) return;
    $('#libList').innerHTML = '<div class="empty">Library unavailable</div>';
    $('#libDetail').textContent = error.message + ' · Click Refresh to try again.';
    return;
  }
  LIB.sort((a, b) => (b.first || '').localeCompare(a.first || ''));
  bySource.clear();
  for (const event of LIB) {
    if (!event.importedFrom) continue;
    for (const key of [event.importedFrom, eventKey(event.importedFrom)]) {
      if (key && !bySource.has(key)) bySource.set(key, event);
    }
  }
  updateImpButtons();
  await drawLibrary(keep);
}
async function drawLibrary(keep) {
  const L = $('#libList'), listTop = L.scrollTop;
  const query = $('#librarySearch').value.trim().toLowerCase();
  const visible = query ? LIB.filter(ev => [ev.name, ev.comment, ev.first,
    ...ev.events.flatMap(m => [m.city, m.street, reasonOf(m.reason).label])].join(' ').toLowerCase().includes(query)) : LIB;
  L.replaceChildren();
  $('#eventCount').textContent = String(visible.length);
  if (!visible.length) {
    detailRequest++;
    videoPreviews.disconnect();
    selLib = null;
    $('#libDetail').innerHTML = LIB.length ? '<div class="empty">No matching events. Try another search.</div>' :
      '<div class="library-empty"><h2>Your library is empty</h2><p>Import a folder or browse events on your Tesla USB drive.</p><button class="pri" data-nav="vImport">Import a folder</button> <button data-nav="vUsb">Browse Tesla USB</button></div>';
    return;
  }
  const monthCounts = new Map();
  for (const ev of visible) {
    const key = ev.first?.slice(0, 7) || 'other';
    monthCounts.set(key, (monthCounts.get(key) || 0) + 1);
  }
  let lastMonth = null;
  visible.forEach(ev => {
    const mk = ev.first ? ev.first.slice(0, 7) : 'other';
    if (mk !== lastMonth) {
      const h = document.createElement('div'); h.className = 'dayhead libmonth';
      const n = monthCounts.get(mk);
      h.innerHTML = `<b>${mk === 'other' ? 'Other' : new Date(mk + '-15T12:00').toLocaleDateString('en-CA', { month: 'long', year: 'numeric' })}</b><span class="w">${plural(n, 'event')}</span>`;
      L.appendChild(h); lastMonth = mk;
    }
    const d = document.createElement('button'); d.className = 'card'; d.dataset.path = ev.path;
    const when = ev.first ? fmtD(segDate(ev.first)) : '';
    const reasons = [...new Set(ev.events.map(m => reasonOf(m.reason).label))];
    d.innerHTML = `<div class="n">${esc(ev.name)}</div>${ev.comment ? `<div class="cmt">💬 ${esc(ev.comment)}</div>` : ''}<div class="m">${when}${ev.first && ev.last !== ev.first ? ' → ' + fmtT(segDate(ev.last)) : ''}</div>
      <div class="chips"><span class="chip">${plural(ev.segments, 'clip')}</span>${ev.photos ? `<span class="chip">${plural(ev.photos, 'photo')}</span>` : ''}${ev.videos ? `<span class="chip">${plural(ev.videos, 'video')}</span>` : ''}<span class="chip">${MB(ev.size)}</span>${reasons.map(r => `<span class="chip">${esc(r)}</span>`).join('')}</div>`;
    d.onclick = () => showLib(ev);
    L.appendChild(d);
  });
  L.scrollTop = listTop;
  const again = keep && visible.find(e => e.path === keep);
  await showLib(again || visible[0], !!again);
}
async function showLib(summary, restore = false) {
  const request = ++detailRequest;
  const D = $('#libDetail');
  const previousTop = restore ? D.scrollTop : 0;
  selLib = summary;
  D.textContent = 'Loading event…';
  let ev;
  try { ev = await api('/api/event?p=' + encodeURIComponent(summary.path)); }
  catch (error) {
    if (request === detailRequest) D.textContent = error.message;
    return;
  }
  if (request !== detailRequest) return;
  requestAnimationFrame(() => { if (request === detailRequest) D.scrollTop = previousTop; });
  videoPreviews.disconnect();
  selLib = ev;
  document.querySelectorAll('.card').forEach(c => { const selected = c.dataset.path === ev.path; c.classList.toggle('sel', selected); c.setAttribute('aria-pressed', String(selected)); });
  const VS = videoSets(ev);
  const evTimes = ev.events.map(m => ({ t: new Date(m.timestamp), m }));
  const flagged = s => { const a = segDate(s.start), b = new Date(a.getTime() + 61000); return evTimes.find(x => x.t >= a && x.t < b); };
  D.innerHTML = `
    <h2>${esc(ev.name)}</h2>${ev.comment ? `<div class="cmt" style="font-size:14px;margin:4px 0 6px">💬 ${esc(ev.comment)}</div>` : ''}
    <div class="muted">${ev.first ? fmtD(segDate(ev.first)) + ' → ' + fmtT(segDate(ev.last)) + ' · ' : ''}${ev.segments.length} clips · ${MB(ev.size)}</div>
    ${ev.events.map(m => `<div class="muted" style="margin-top:4px"><span class="dot" style="background:${reasonOf(m.reason).color};vertical-align:-1px"></span> ${reasonOf(m.reason).label}${force(m.reason)} at ${[fmtT(new Date(m.timestamp)), [m.street, m.city].filter(Boolean).join(', ')].filter(Boolean).map(esc).join(' · ')}</div>`).join('')}
    <div class="row">
      ${ev.segments.length ? '<button class="pri" id="dPlay">Play all clips</button>' : ''}
      <button id="dOpen">Open folder</button>
      <span style="flex:1"></span>
      ${ev.canDeleteEvent ? '<button class="del" id="dDel">Delete event</button>' : '<span class="muted">Mixed folder · delete individual files only</span>'}
    </div>
    ${ev.segments.length ? `<h3>Recorded clips</h3>
    <div class="selbar" id="segSel"><span id="segSelTxt"></span><span class="sp"></span><button id="segSelClear">Clear</button><button class="del" id="segSelDel">🗑 Delete selected</button></div>
    <div class="table-scroll"><table class="segs"><tr><th style="width:34px"><input type="checkbox" id="segAll" title="Select all"></th><th>Start</th><th>Folder</th><th>Cameras</th><th>Size</th><th></th></tr>
    ${ev.segments.map((s, i) => { const f = flagged(s); return `<tr class="${f ? 'flag' : ''}" data-row="${i}"><td><input type="checkbox" class="segck" aria-label="Select clip ${i + 1}" data-i="${i}"></td><td>${fmtT(segDate(s.start))}${f ? ` <b class="event-marker">⚑ ${reasonOf(f.m.reason).label}</b>` : ''}</td><td class="muted">${esc(s.sub || '—')}</td><td>${Object.keys(s.cams).length}</td><td>${MB(s.size)}</td>
      <td style="text-align:right;white-space:nowrap"><button data-play="${i}" aria-label="Play clip ${i + 1}">Play</button> <button class="del" data-dseg="${i}" aria-label="Delete clip ${i + 1}">Delete</button></td></tr>`; }).join('')}
    </table></div>` : ''}
    ${(() => { const { sets, loose } = VS;
      const tile = t => `<div class="vtile" data-vset="${t.set}" data-vi="${t.k}">
          <button class="vthumb" aria-label="Play ${esc(t.label)}"><video preload="metadata" muted data-src="${media(t.v.path)}#t=3"></video><span class="vdur"></span><span class="vplay">▶</span></button>
          <div class="vinfo"><b>${esc(t.label)}</b><span class="muted">${MB(t.v.size)}</span><button class="del" data-dvid="${t.i}" aria-label="Delete ${esc(t.label)} video">Delete</button></div></div>`;
      return (sets.length ? `<h3>Merged videos</h3>` + sets.map((s, si) => `<div class="vset">
          <div class="vsethead"><span>${esc(s.title)}</span><span class="muted">${plural(s.items.length, 'video')} · ${MB(s.items.reduce((t, x) => t + x.v.size, 0))}</span></div>
          <div class="vgrid">${s.items.map(tile).join('')}</div></div>`).join('') : '') +
        (loose.length ? `<h3>Other videos</h3><div class="vgrid">${loose.map(tile).join('')}</div>` : ''); })()}
    ${ev.photos.length ? `<h3>Photos (${ev.photos.length})</h3><div class="photos">${ev.photos.map((p, i) => `<div class="ph"><img loading="lazy" decoding="async" src="${thumb(p.path)}" data-big="${media(p.path)}" title="${esc(p.name)}" alt="${esc(p.name)}"><button class="del" data-dph="${i}">🗑</button></div>`).join('')}</div>` : ''}
    ${ev.others.length ? `<h3>Other files</h3><ul class="files">${ev.others.map((o, i) => `<li>${esc(o.name)} <span class="muted">${MB(o.size)}</span> <button class="del" data-doth="${i}" style="padding:1px 6px">🗑</button></li>`).join('')}</ul>` : ''}`;
  const P = $('#dPlay'); if (P) P.onclick = () => openPlayer(libToPlayer(ev), 0, 0, false);
  $('#dOpen').onclick = () => api('/api/reveal', { path: ev.path });
  if ($('#dDel')) $('#dDel').onclick = async () => { if (await del([ev.path], `the whole event "${ev.name}" (${MB(ev.size)})`)) loadLib(); };
  D.querySelectorAll('[data-play]').forEach(b => b.onclick = () => openPlayer(libToPlayer(ev), +b.dataset.play, 0, true));
  D.querySelectorAll('[data-dseg]').forEach(b => b.onclick = async () => { const s = ev.segments[+b.dataset.dseg]; if (await del(Object.values(s.cams), `the ${fmtT(segDate(s.start))} clip`)) loadLib(ev.path); });
  // ---- multi-select: tick boxes, Shift-click for a range, then delete them together
  const cks = [...D.querySelectorAll('.segck')]; let lastCk = null;
  const refreshSel = () => {
    const sel = cks.filter(c => c.checked).map(c => ev.segments[+c.dataset.i]);
    D.querySelectorAll('tr[data-row]').forEach(tr => tr.classList.toggle('picked', cks[+tr.dataset.row].checked));
    const bar = $('#segSel'); if (!bar) return;
    bar.style.display = sel.length ? 'flex' : 'none';
    $('#segSelTxt').innerHTML = `<b>${plural(sel.length, 'clip')}</b> selected · ${MB(sel.reduce((t, s) => t + s.size, 0))}` +
      (sel.length ? ` · ${fmtT(segDate(sel[0].start))} → ${fmtT(segDate(sel[sel.length - 1].start))}` : '');
    const all = $('#segAll'); if (all) { all.checked = sel.length === cks.length; all.indeterminate = sel.length > 0 && sel.length < cks.length; }
  };
  const pick = (i, val, shift) => {                    // set row i (or the range from the last one, with Shift)
    if (shift && lastCk !== null) { const [a, b] = [Math.min(lastCk, i), Math.max(lastCk, i)]; for (let k = a; k <= b; k++) cks[k].checked = val; }
    else cks[i].checked = val;
    lastCk = i; refreshSel();
  };
  cks.forEach(c => c.addEventListener('click', e2 => pick(+c.dataset.i, c.checked, e2.shiftKey)));
  D.querySelectorAll('tr[data-row]').forEach(tr => tr.addEventListener('click', e2 => {      // click anywhere on the row
    if (e2.target.closest('button, input, a')) return;
    const i = +tr.dataset.row; pick(i, !cks[i].checked, e2.shiftKey);
  }));
  if ($('#segAll')) $('#segAll').onclick = () => { cks.forEach(c => c.checked = $('#segAll').checked); refreshSel(); };
  if ($('#segSelClear')) $('#segSelClear').onclick = () => { cks.forEach(c => c.checked = false); refreshSel(); };
  if ($('#segSelDel')) $('#segSelDel').onclick = async () => {
    const sel = cks.filter(c => c.checked).map(c => ev.segments[+c.dataset.i]);
    if (sel.length && await del(sel.flatMap(s => Object.values(s.cams)), `${plural(sel.length, 'clip')} (${MB(sel.reduce((t, s) => t + s.size, 0))}, all cameras)`)) loadLib(ev.path);
  };
  refreshSel();
  const one = (sel, arr, label) => D.querySelectorAll(sel).forEach(b => b.onclick = async ev2 => { ev2.stopPropagation(); const it = arr[+Object.values(b.dataset)[0]]; if (await del([it.path], `"${it.name}"`)) loadLib(ev.path); });
  one('[data-dvid]', ev.videos); one('[data-dph]', ev.photos); one('[data-doth]', ev.others);
  D.querySelectorAll('img[data-big]').forEach(i => i.onclick = () => { $('#lightbox img').src = i.dataset.big; $('#lightbox').style.display = 'flex'; });
  D.querySelectorAll('.vtile').forEach(t => {
    const v = t.querySelector('video');
    videoPreviews.observe(v);
    v.addEventListener('loadedmetadata', () => { t.querySelector('.vdur').textContent = fmtDur(v.duration); });
    t.addEventListener('click', e2 => { if (e2.target.closest('[data-dvid]')) return;
      const list = t.dataset.vset === 'loose' ? VS.loose : VS.sets[+t.dataset.vset].items;
      const title = t.dataset.vset === 'loose' ? 'Other videos' : VS.sets[+t.dataset.vset].title;
      openViewer(ev, title, list, +t.dataset.vi); });
  });
}
// ---- merged videos: group "<name> - 4 cameras / front / back / ..." into sets
const VKIND = [['4 cameras', 'All 4 cameras'], ['4-camera grid', 'All 4 cameras'], ['front', 'Front'], ['back', 'Rear'], ['left_repeater', 'Left side'], ['right_repeater', 'Right side']];
function videoSets(ev) {
  const sets = [], loose = [], byKey = {};
  ev.videos.forEach((v, i) => {
    const base = v.name.split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
    const m = base.match(/^(.*) - (4 cameras|4-camera grid|front|back|left_repeater|right_repeater)$/);
    if (!m) { loose.push({ v, i, label: base, set: 'loose' }); return; }
    if (!(m[1] in byKey)) {
      let title = m[1].startsWith(ev.name) ? m[1].slice(ev.name.length).replace(/^ - /, '') : m[1];
      title = title.replace(/^(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2}) to (\d{2})-(\d{2})-(\d{2})$/, '$2:$3:$4 → $5:$6:$7')
                   .replace(/ - (\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2}) to (\d{2})-(\d{2})-(\d{2})$/, ' · $2:$3:$4 → $5:$6:$7');
      byKey[m[1]] = sets.length; sets.push({ title: title || 'Full event', items: [] });
    }
    const k = VKIND.findIndex(x => x[0] === m[2]);
    sets[byKey[m[1]]].items.push({ v, i, label: VKIND[k][1], order: k < 2 ? 0 : k, set: byKey[m[1]] });
  });
  sets.forEach(s => { s.items.sort((a, b) => a.order - b.order); s.items.forEach((x, k) => x.k = k); });
  loose.forEach((x, k) => x.k = k);
  return { sets, loose };
}
const fmtDur = s => !isFinite(s) ? '' : (s >= 3600 ? Math.floor(s / 3600) + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0') : Math.floor(s / 60)) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
// ---- single-video viewer: switch between the videos of a set and keep the same moment
let VW = null;
function openViewer(ev, title, list, k) {
  VW = { ev, list, k };
  $('#vwTitle').textContent = ev.name; $('#vwSet').textContent = title;
  $('#vwTabs').innerHTML = list.map((x, j) => `<button data-vk="${j}" title="${j + 1}">${esc(x.label)}</button>`).join('');
  $('#vwTabs').querySelectorAll('button').forEach(b => b.onclick = () => vwShow(+b.dataset.vk, true));
  $('#vview').style.display = 'flex'; vwShow(k, false);
}
function vwShow(k, keepTime) {
  const vid = $('#vwVideo'), t = keepTime ? vid.currentTime : 0, was = keepTime ? !vid.paused : true;
  VW.k = k; const x = VW.list[k];
  vid.src = media(x.v.path);
  vid.onloadedmetadata = () => { if (t) vid.currentTime = Math.min(t, vid.duration - 0.1); if (was) vid.play().catch(() => {}); };
  $('#vwTabs').querySelectorAll('button').forEach(b => b.classList.toggle('on', +b.dataset.vk === k));
  $('#vwInfo').textContent = `${x.label} · ${MB(x.v.size)}`;
}
function closeViewer() { const vid = $('#vwVideo'); vid.pause(); vid.removeAttribute('src'); vid.load(); $('#vview').style.display = 'none'; VW = null; }
$('#vwClose').onclick = closeViewer;
$('#vview').addEventListener('click', e => { if (e.target.id === 'vview') closeViewer(); });
$('#vwOpen').onclick = () => VW && api('/api/reveal', { path: VW.list[VW.k].v.path });
document.addEventListener('keydown', e => {
  if (!VW || (e.target.matches && e.target.matches('input, textarea'))) return;
  e.stopPropagation();                                  // keep the main player's shortcuts out of it
  if (e.key === 'Escape') closeViewer();
  else if (/^[1-9]$/.test(e.key) && +e.key <= VW.list.length) vwShow(+e.key - 1, true);
  else if (e.key === ' ') { e.preventDefault(); const v = $('#vwVideo'); v.paused ? v.play() : v.pause(); }
  else if (e.key === 'ArrowRight') { $('#vwVideo').currentTime += 5; e.preventDefault(); }
  else if (e.key === 'ArrowLeft') { $('#vwVideo').currentTime -= 5; e.preventDefault(); }
}, true);
$('#lightbox').onclick = () => $('#lightbox').style.display = 'none';
function libToPlayer(ev) {
  const m = ev.events[0];
  return { title: ev.name, segs: ev.segments, eventTs: m ? m.timestamp : null,
           eventTimes: ev.events.map(x => new Date(x.timestamp).getTime()),
           outDir: joinPath(ev.path, 'Merged videos'), onDeleted: () => loadLib(ev.path) };
}

// ---------------------------------------------------------------- USB
let selectedRoot = null, usbRequest = 0;
let usbLoaded = false, usbMap = null, USB = [], usbFitFor = null, usbGroups = [];
async function loadUsb() {
  if (usbLoaded) return; usbLoaded = true;
  const request = ++usbRequest;
  const side = $('#usbSide');
  const keepScroll = side.scrollTop, hadList = !!$('#ulist');           // refresh in place: keep your spot
  if (!hadList) side.innerHTML = '<div class="empty">Scanning the Tesla USB…</div>';
  else side.classList.add('refreshing');
  let r; try { r = await api('/api/usb'); } catch (e) { usbLoaded = false; side.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  finally { side.classList.remove('refreshing'); }
  if (request !== usbRequest) return;
  if (!r.roots.includes(selectedRoot)) selectedRoot = r.roots[0];
  USB = r.events.filter(e => (e.root || r.roots.find(root => e.path.startsWith(root + SEP))) === selectedRoot);
  copyChecks.clear();
  loadUsb.restore = hadList ? keepScroll : 0;
  if (!r.roots.length) {
    if (usbMap) usbMap.eachLayer(l => { if (l instanceof L.CircleMarker) usbMap.removeLayer(l); });
    side.innerHTML = '<div class="empty">No Tesla drive connected.<br>Plug it in and it will show up here by itself.</div>'; return;
  }
  if (window.L && !usbMap) {
    usbMap = L.map('usbMap');
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Tiles &copy; Esri' }).addTo(usbMap);
    usbMap.on('popupopen', updateImpButtons);
  }
  if (!window.L) $('#usbMap').textContent = 'Connect to the internet to load the map. Your footage is available in the event list.';
  usbGroups.forEach(g => usbMap.removeLayer(g)); usbGroups = [];
  const counts = {}, layers = {}, markers = new Map();
  REASONS.forEach(x => { if (usbMap) { layers[x.key] = L.layerGroup().addTo(usbMap); usbGroups.push(layers[x.key]); } counts[x.key] = 0; });
  USB.filter(e => e.kind !== 'RecentClips').forEach(e => counts[reasonOf(e.meta.reason).key]++);
  const withLoc = usbMap ? USB.filter(e => [e.meta.est_lat, e.meta.est_lon].every(n => n != null && n !== '' && Number.isFinite(Number(n)))) : [];
  withLoc.forEach(e => {
    const R = reasonOf(e.meta.reason);
    const m = L.circleMarker([+e.meta.est_lat, +e.meta.est_lon], { radius: R.key === 'object' ? 4 : 7, color: '#0f1115', weight: 1.5, fillColor: R.color, fillOpacity: .9 })
      .bindPopup(`<b>${R.label}${force(e.meta.reason)}</b><br>${fmtD(new Date(e.meta.timestamp))}<br>${esc([e.meta.street, e.meta.city].filter(Boolean).join(', '))}<br><br><button class="pri" data-uplay="${esc(e.path)}">▶ Watch</button> <button data-uimp="${esc(e.path)}">⤓ Import</button>`);
    m.addTo(layers[R.key]); markers.set(e.path, m);
  });
  const fitKey = selectedRoot;                                   // zoom to fit only for a newly connected drive
  if (withLoc.length && usbFitFor !== fitKey) { usbMap.fitBounds(L.latLngBounds(withLoc.map(e => [+e.meta.est_lat, +e.meta.est_lon])), { padding: [30, 30] }); usbFitFor = fitKey; }
  const hide = usbHidden;             // remembered filter choices ("person nearby" hidden from the list by default)
  const picker = r.roots.length > 1 ? `<label class="drive-picker">Tesla drive
    <select id="selectedDrive">${r.roots.map(root => `<option ${root === selectedRoot ? 'selected' : ''}>${esc(root)}</option>`).join('')}</select></label>` : '';
  side.innerHTML = picker + DRIVES.filter(d => d.root === selectedRoot).map(d => `<div class="usbhead">💾 <b>${esc(d.label || 'Tesla drive')} (${esc(d.drive)})</b> · ${d.total ? MB(d.total - d.free) + ' used of ' + MB(d.total) : 'Space unavailable'}
      <button class="mini" data-eject="${esc(d.drive)}" style="float:right">⏏ Eject</button>
      <div class="bar"><i style="width:${d.total ? Math.round((d.total - d.free) / d.total * 100) : 0}%"></i></div></div>`).join('') +
    `<div class="filters"><div class="muted" style="margin-bottom:6px">${USB.length} events on ${esc(selectedRoot)}</div>${REASONS.filter(x => counts[x.key]).map(x => `<label><input type="checkbox" data-f="${x.key}" ${hide.has(x.key) ? '' : 'checked'}><span class="dot" style="background:${x.color}"></span>${x.label}<span class="cnt">${counts[x.key]}</span></label>`).join('')}</div><div id="ulist"></div>`;
  if ($('#selectedDrive')) $('#selectedDrive').onchange = event => {
    selectedRoot = event.target.value;
    if (cur?.usbPath && P.style.display === 'flex') closePlayer();
    usbLoaded = false; loadUsb();
  };
  const draw = () => {
    const on = new Set([...side.querySelectorAll('[data-f]')].filter(c => c.checked).map(c => c.dataset.f));
    if (usbMap) REASONS.forEach(x => on.has(x.key) ? usbMap.addLayer(layers[x.key]) : usbMap.removeLayer(layers[x.key]));
    const list = USB.filter(e => e.kind === 'RecentClips' || on.has(reasonOf(e.meta.reason).key))
      .sort((a, b) => (b.meta.timestamp || 'z').localeCompare(a.meta.timestamp || 'z'));
    buildDays(list);
    let lastDay = null;
    $('#ulist').innerHTML = list.map(e => {
      const k = dayOf(e), D = DAYS.get(k);
      const head = k !== lastDay && D ? `<div class="dayhead"><div><b>${fmtDay(k)}</b><div class="w">${plural(D.events.length, 'event')}${D.recent.length ? ` + ${plural(D.recent.length, 'RecentClips minute')}` : ''} · ${MB(D.size)}</div></div>
        <button class="del" data-delday="${k}" title="Permanently delete visible recordings for this date on the selected drive">Delete shown…</button></div>` : '';
      lastDay = k;
      const R = e.kind === 'RecentClips' ? { label: 'RecentClips (rolling buffer)', color: '#555' } : reasonOf(e.meta.reason);
      return head + (() => {
      const when = e.meta.timestamp ? fmtD(new Date(e.meta.timestamp)) : (e.first ? fmtD(segDate(e.first)) : '');
      return `<div class="uitem" data-upath="${esc(e.path)}"><span class="dot" style="background:${R.color};margin-top:3px"></span><div><div class="t">${R.label}${force(e.meta.reason)}</div><div class="w">${when} · ${esc([e.meta.street, e.meta.city].filter(Boolean).join(', ') || e.kind)} · ${MB(e.size)}</div></div>
        <div class="acts"><button data-uplay="${esc(e.path)}" title="Watch">▶</button><button data-uimp="${esc(e.path)}" style="min-width:74px">⤓ Import</button><button class="del" data-udel="${esc(e.path)}" title="Delete from USB">🗑</button></div></div>`;
      })();
    }).join('') || '<div class="empty">No recordings match these filters.</div>';
    for (const row of side.querySelectorAll('.uitem')) {
      const label = document.createElement('div');
      label.className = 'copy-state';
      row.querySelector('.w').after(label);
    }
    updateImpButtons(); if (cur && cur.usbPath && P.style.display === 'flex') markPlaying(cur.usbPath);
    $('#ulist').querySelectorAll('.uitem').forEach(d => d.onclick = ev => { if (ev.target.closest('button')) return; const m = markers.get(d.dataset.upath); if (m) { usbMap.setView(m.getLatLng(), 16); m.openPopup(); } });
  };
  side.querySelectorAll('[data-f]').forEach(c => c.onchange = () => {
    if (c.checked) usbHidden.delete(c.dataset.f); else usbHidden.add(c.dataset.f);
    localStorage.setItem('usbHidden', JSON.stringify([...usbHidden])); draw();
  });
  draw();
  side.scrollTop = loadUsb.restore || 0;
}
const usbHidden = new Set((() => { try { return JSON.parse(localStorage.getItem('usbHidden')); } catch {} })() || ['object']);
const usbByPath = p => USB.find(e => e.path === p);

// ---- days on the drive: every event folder of that date + that date's RecentClips minutes
let DAYS = new Map();
const ymd = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
function dayOf(e) {
  if (e.kind === 'RecentClips') { const s = e.segments[e.segments.length - 1]; return s ? s.start.slice(0, 10) : ''; }
  return e.meta.timestamp ? ymd(new Date(e.meta.timestamp)) : (e.first || '').slice(0, 10);
}
const fmtDay = k => new Date(k + 'T12:00:00').toLocaleDateString('en-CA', { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' });
function buildDays(visible) {
  DAYS = new Map();
  const get = k => { if (!DAYS.has(k)) DAYS.set(k, { events: [], recent: [], size: 0 }); return DAYS.get(k); };
  visible.forEach(e => {
    if (e.kind === 'RecentClips') e.segments.forEach(s => { const D = get(s.start.slice(0, 10)); D.recent.push(s); D.size += s.size || 0; });
    else { const D = get(dayOf(e)); D.events.push(e); D.size += e.size || 0; }
  });
}
async function deleteDay(k) {
  const D = DAYS.get(k); if (!D) return;
  if (D.events.some(e => impState(e.path).state === 'copying')) return alert('An event from this day is still being copied to your library. Wait for the import to finish, then try again.');
  const byType = {};
  D.events.forEach(e => { const l = reasonOf(e.meta.reason).label; byType[l] = (byType[l] || 0) + 1; });
  const lines = Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([l, n]) => `   • ${n} × ${l}`);
  if (D.recent.length) lines.push(`   • ${plural(D.recent.length, 'minute')} of RecentClips`);
  const hidden = USB.filter(e => e.kind !== 'RecentClips' && dayOf(e) === k && !D.events.includes(e)).length;
  const root = selectedRoot;
  const msg = `Permanently delete these recordings for ${fmtDay(k)} from ${root}?\n\n${lines.join('\n')}\nTotal ${MB(D.size)}\n` +
    (hidden ? `\n${plural(hidden, 'hidden event')} excluded.\n` : '') +
    '\nThis action skips backup verification. Use Check saved copy on an individual event to verify before deleting.';
  if (!confirm(msg)) return;
  if (P.style.display === 'flex' && cur && cur.usbPath && (D.events.some(e => e.path === cur.usbPath) || (D.recent.length && usbByPath(cur.usbPath)?.kind === 'RecentClips'))) closePlayer();
  const paths = D.events.map(e => e.path).concat(...D.recent.map(s => Object.values(s.cams)));
  try {
    await api('/api/delete', { paths, root });
    toast(`Deleted shown recordings for ${fmtDay(k)} from the drive (${MB(D.size)}).`, 5000);
  } catch (x) { alert('Delete failed: ' + x.message); }
  usbLoaded = false; loadUsb();
}
function usbName(e) {
  const d = eventDate(e);
  const ds = d.toLocaleDateString('en-CA') + ' ' + String(d.getHours()).padStart(2, '0') + String(d.getMinutes()).padStart(2, '0');
  const R = e.kind === 'RecentClips' ? 'RecentClips' : reasonOf(e.meta.reason).label;
  const where = e.meta.street || e.meta.city || '';
  return `${ds} ${R}${where ? ' - ' + where : ''}`;
}
// ---- import dialog: comment + what to make; saved as Library\YYYY\YYYY-MM Month\<date time type - place - comment>
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
let impEvent = null;
const impPrefs = (() => { try { return JSON.parse(localStorage.getItem('impPrefs')) || { grid: true, sep: false }; } catch { return { grid: true, sep: false }; } })();
function eventDate(e) { return e.meta.timestamp ? new Date(e.meta.timestamp) : e.first ? segDate(e.first) : new Date(e.mtime * 1000); }
const impDate = e => ymd(eventDate(e));
const cleanName = s => s.replace(/[<>:"/\\|?*]+/g, ' ').replace(/\s+/g, ' ').trim().replace(/\.+$/, '');
function impPreview() {
  const e = impEvent, date = impDate(e), [y, m] = date.split('-'), c = cleanName($('#impCmt').value);
  const folder = cleanName(usbName(e) + (c ? ' - ' + c : ''));
  const makes = ['original clips'].concat($('#impGrid').checked ? ['4-camera merged video'] : [], $('#impSep').checked ? ['a video per camera'] : []);
  $('#impPath').innerHTML = `Saved to:<br>${esc(joinPath(LIBRARY, y, y + '-' + m + ' ' + MONTHS[+m - 1]))}${SEP}<b>${esc(folder)}</b><br>with ${makes.join(', ')}`;
}
// where a drive event lives on the PC: Library\YYYY\YYYY-MM Month\<date time type - place>
function usbEventDir(e) { const [y, m] = impDate(e).split('-'); return joinPath(LIBRARY, y, y + '-' + m + ' ' + MONTHS[+m - 1], cleanName(usbName(e))); }
function openImport(e) {
  impEvent = e;
  $('#impExisting').hidden = !LIB.length;
  $('#impWhat').textContent = `${usbName(e)} · ${plural(e.segments.length, 'minute')} · ${MB(e.size)}`;
  $('#impCmt').value = ''; $('#impGrid').checked = HAS_FFMPEG && impPrefs.grid; $('#impSep').checked = HAS_FFMPEG && impPrefs.sep;
  $('#impGrid').disabled = $('#impSep').disabled = !HAS_FFMPEG;
  $('#mergeHelp').hidden = HAS_FFMPEG;
  impPreview(); $('#impDlg').style.display = 'flex'; setTimeout(() => $('#impCmt').focus(), 30);
}
['impCmt', 'impGrid', 'impSep'].forEach(id => $('#' + id).addEventListener('input', impPreview));
$('#impDlgCancel').onclick = () => $('#impDlg').style.display = 'none';
$('#impCmt').addEventListener('keydown', ev => { if (ev.key === 'Enter') $('#impDlgGo').click(); if (ev.key === 'Escape') $('#impDlgCancel').click(); });
const reviewJobs = new Set();
$('#impDlgGo').onclick = () => saveEvent(false);
$('#impSaveDelete').onclick = () => saveEvent(true);
$('#impExisting').onclick = () => { $('#impDlg').style.display = 'none'; reviewCopy(impEvent.path); };
async function saveEvent(reviewAfter) {
  const e = impEvent; if (!e || IMPORT_STARTING.has(e.path)) return;
  impPrefs.grid = $('#impGrid').checked; impPrefs.sep = $('#impSep').checked; localStorage.setItem('impPrefs', JSON.stringify(impPrefs));
  IMPORT_STARTING.add(e.path); setTimeout(() => IMPORT_STARTING.delete(e.path), 4000);
  $('#impDlg').style.display = 'none';
  try {
    copyChecks.delete(e.path);
    const job = await api('/api/import', { src: e.path, name: usbName(e), date: impDate(e), comment: $('#impCmt').value,
      grid: impPrefs.grid, separate: impPrefs.sep, organized: true });
    if (reviewAfter) reviewJobs.add(job.id);
    toast(`Copying to your library: ${job.name}`); pollJobs();
  } catch (x) { alert(x.message); }
};

// ---- live Tesla drive detection: checks every 3 s for a drive with a TeslaCam folder
let DRIVES = [], driveSig = null, driveHidden = false;
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
async function checkDrives() {
  let d; try { d = await (await fetch('/api/drives')).json(); } catch { return setTimeout(checkDrives, 5000); }
  const sig = d.map(x => x.root).join('|');
  if (driveSig !== null && sig !== driveSig) {
    const added = d.filter(x => !DRIVES.some(o => o.root === x.root)), removed = DRIVES.filter(o => !d.some(x => x.root === o.root));
    DRIVES = d; driveHidden = false; copyChecks.clear();
    if (added.length) showDriveBar('on', added[0]); else if (removed.length) showDriveBar('gone', removed[0]);
    usbLoaded = false; if ($('#vUsb').classList.contains('on')) loadUsb();
  } else if (driveSig === null) { DRIVES = d; if (d.length) showDriveBar('on', d[0]); }
  else DRIVES = d;
  driveSig = sig;
  const b = $('#usbBadge'); b.style.display = d.length ? '' : 'none'; b.textContent = d.map(x => x.drive).join(' ');
  b.title = d.length ? 'Tesla drive connected' : '';
  setTimeout(checkDrives, 3000);
}
function showDriveBar(state, d) {
  const bar = $('#driveBar'); if (driveHidden) return;
  bar.classList.toggle('gone', state === 'gone');
  if (state === 'gone') {
    $('#driveMsg').innerHTML = `⏏ Tesla drive <b>${esc(d.label || '')} (${esc(d.drive)})</b> was removed.`;
    $('#driveBtns').innerHTML = '';
  } else {
    const newest = d.newest ? fmtD(segDate(d.newest)) : 'no saved events';
    $('#driveMsg').innerHTML = `💾 Tesla drive connected: <b>${esc(d.label || 'Tesla drive')} (${esc(d.drive)})</b> · ${plural(d.saved, 'saved event')}, ${plural(d.sentry, 'Sentry event')} · newest ${newest}`;
    $('#driveBtns').innerHTML = `<button class="pri" id="driveOpen">Open Tesla USB</button> <button data-eject="${esc(d.drive)}">⏏ Eject</button>`;
    $('#driveOpen').onclick = () => { document.querySelector('.tab[data-v="vUsb"]').click(); };
  }
  bar.style.display = 'flex';
  if (state === 'gone') setTimeout(() => { if (bar.classList.contains('gone')) bar.style.display = 'none'; }, 8000);
}
$('#driveX').onclick = () => { driveHidden = true; $('#driveBar').style.display = 'none'; };
checkDrives();

document.addEventListener('click', async ev => {
  const dd = ev.target.closest('[data-delday]');
  if (dd) return deleteDay(dd.dataset.delday);
  const ej = ev.target.closest('[data-eject]');
  if (ej) {
    const drive = ej.dataset.eject;
    if (P.style.display === 'flex') closePlayer();            // let go of any open video files
    ej.disabled = true; ej.textContent = 'Ejecting…';
    try { await api('/api/eject', { drive }); toast(`✅ ${drive} ejected. It's safe to unplug the drive.`, 6000); }
    catch (e) { alert(e.message); ej.disabled = false; ej.textContent = '⏏ Eject'; }
    return;
  }
  const pl = ev.target.closest('[data-uplay]'), im = ev.target.closest('[data-uimp]'), dl = ev.target.closest('[data-udel]');
  if (pl) {
    const e = usbByPath(pl.dataset.uplay); if (!e) return;
    openPlayer({ title: (e.kind === 'RecentClips' ? 'RecentClips' : reasonOf(e.meta.reason).label + force(e.meta.reason)) + ' · ' + esc([e.meta.street, e.meta.city].filter(Boolean).join(', ')),
      segs: e.segments, eventTs: e.meta.timestamp, outDir: joinPath(usbEventDir(e), 'Merged videos'), exportTitle: usbName(e), floating: true, usbPath: e.path,
      onDeleted: () => { usbLoaded = false; loadUsb(); } }, null, 0, true);
    markPlaying(e.path); updateImpButtons();
  }
  if (im) {
    const e = usbByPath(im.dataset.uimp); if (!e) return;
    const st = impState(e.path);
    if (st.state === 'copying' || IMPORT_STARTING.has(e.path)) return;   // ignore double-clicks
    IMPORT_STARTING.add(e.path); setTimeout(() => IMPORT_STARTING.delete(e.path), 4000);
    document.querySelectorAll('[data-uimp]').forEach(b => { if (b.dataset.uimp === e.path) { b.disabled = true; b.textContent = 'Starting…'; } });
    IMPORT_STARTING.delete(e.path); updateImpButtons();
    if (st.state === 'done') return reviewCopy(e.path, st.dest);
    openImport(e);
  }
  if (dl) { const e = usbByPath(dl.dataset.udel);
    if (!e || impState(e.path).state === 'copying') return;
    const saved = savedCopy(e.path);
    if (saved) return reviewCopy(e.path, saved.path);
    if (await del([e.path], `this event (${MB(e.size)})`)) { usbLoaded = false; loadUsb(); } }
});

// ---------------------------------------------------------------- import
$('#impSrc').oninput = () => { $('#impGo').disabled = !$('#impSrc').value.trim(); if (!$('#impName').dataset.touched) $('#impName').value = $('#impSrc').value.replace(/[\\/]+$/, '').split(/[\\/]/).pop(); };
$('#impName').oninput = () => $('#impName').dataset.touched = 1;
$('#impGo').onclick = async () => {
  const src = $('#impSrc').value.trim(); if (!src) return;
  $('#impGo').disabled = true;
  try {
    await api('/api/import', { src, name: $('#impName').value.trim() });
    $('#impSrc').value = ''; $('#impName').value = ''; delete $('#impName').dataset.touched;
    $('.tab[data-v="vActivity"]').click();
  }
  catch (e) { $('#impGo').disabled = false; alert('Import failed: ' + e.message); }
};
// ---- import state per drive event: idle / copying N% / done (on the PC)
let JOBS_NOW = [];
const IMPORT_STARTING = new Set();
// Mount names and drive letters can change when a USB stick reconnects.
function eventKey(path) {
  return (path || '').replaceAll(String.fromCharCode(92), '/').match(/(?:^|\/)TeslaCam\/(SavedClips\/[^/]+|SentryClips\/[^/]+|RecentClips)\/?$/i)?.[1].toLowerCase();
}
function savedCopy(src) {
  const key = eventKey(src);
  return bySource.get(src) || bySource.get(key);
}

const verifyDialog = $('#verifyDialog');
let reviewSource = '', reviewSerial = 0;
function reviewCopy(src, dest) {
  if (verifyDialog.open) return;
  reviewSource = src;
  $('#verifySave').disabled = $('#verifyClose').disabled = $('#verifyDest').disabled = false;
  $('#verifySource').textContent = src;
  const select = $('#verifyDest');
  select.replaceChildren(new Option('Choose a library event', ''));
  LIB.forEach(e => select.add(new Option(e.path.slice(LIBRARY.length + 1), e.path)));
  select.value = dest || savedCopy(src)?.path || '';
  $('#verifyStatus').textContent = 'Choose the event containing your saved originals.';
  verifyDialog.showModal();
  checkSaved(false);
}
async function checkSaved(remove) {
  const src = reviewSource, dest = $('#verifyDest').value;
  const serial = ++reviewSerial;
  const status = $('#verifyStatus');
  $('#verifyProgress').hidden = true;
  $('#verifyDelete').disabled = true;
  $('#verifyCheck').disabled = true;
  $('#verifyOpen').disabled = !dest;
  if (!dest) { status.textContent = 'Choose the event containing your saved originals.'; return; }
  if (remove && !confirm('Permanently delete the verified originals from this Tesla USB event? Your library copy stays saved.')) {
    $('#verifyDelete').disabled = false; $('#verifyCheck').disabled = false; return;
  }
  if (remove && cur?.usbPath === src && P.style.display === 'flex') closePlayer();
  $('#verifySave').disabled = $('#verifyOpen').disabled = remove;
  $('#verifyDest').disabled = $('#verifyClose').disabled = remove;
  status.textContent = remove ? 'Rechecking both copies before deletion…' : 'Comparing the original files byte for byte…';
  const id = crypto.randomUUID();
  copyChecks.delete(src);
  const progress = $('#verifyProgress');
  progress.removeAttribute('value');
  progress.hidden = false;
  const timer = setInterval(async () => {
    try {
      const p = await api('/api/verification?id=' + id);
      if (serial !== reviewSerial || progress.hidden || !p.total) return;
      const pct = Math.floor(100 * p.done / p.total);
      const seconds = p.done ? Math.ceil((p.total - p.done) * p.elapsed / p.done) : 0;
      progress.value = pct;
      status.textContent = `${remove ? 'Rechecking' : 'Verifying'} · ${pct}% · ${MB(p.done)} of ${MB(p.total)}` +
        (seconds ? ` · about ${fmtDur(seconds)} left` : '');
    } catch { /* The verification response reports completion or failure. */ }
  }, 700);
  try {
    const r = await api(remove ? '/api/delete-verified' : '/api/verify-import', { src, dest, id });
    if (serial !== reviewSerial) return;
    if (remove) {
      verifyDialog.close(); usbLoaded = false; await loadUsb();
      toast(`Deleted ${plural(r.files, 'verified file')} from the Tesla USB. Your library copy is saved.`, 6500);
    } else {
      copyChecks.set(src, { dest, label: r.warning ? 'Files match · USB kept' : 'Verified' });
      status.textContent = `Verified · ${plural(r.files, 'file')} match · ${MB(r.bytes)}`;
      if (r.warning) status.textContent += ' · ' + r.warning;
      $('#verifyDelete').disabled = !!r.warning;
    }
  } catch (error) {
    if (serial === reviewSerial) {
      copyChecks.set(src, { dest, label: 'Verification failed' });
      status.textContent = error.message;
    }
  } finally {
    clearInterval(timer);
    if (serial === reviewSerial) progress.hidden = true;
    updateImpButtons();
    if (serial === reviewSerial) {
      $('#verifySave').disabled = $('#verifyCheck').disabled = $('#verifyOpen').disabled = false;
      $('#verifyDest').disabled = $('#verifyClose').disabled = false;
    }
  }
}
$('#verifyDest').onchange = $('#verifyCheck').onclick = () => checkSaved(false);
$('#verifyDelete').onclick = () => checkSaved(true);
$('#verifyClose').onclick = () => verifyDialog.close();
verifyDialog.oncancel = e => { if ($('#verifyClose').disabled) e.preventDefault(); };
verifyDialog.onclose = () => { reviewSerial++; $('#verifyDest').disabled = $('#verifyClose').disabled = false; };
$('#verifySave').onclick = () => {
  const e = usbByPath(reviewSource);
  if (e) { verifyDialog.close(); openImport(e); }
};
$('#verifyOpen').onclick = () => {
  const ev = LIB.find(e => e.path === $('#verifyDest').value);
  if (!ev) return;
  verifyDialog.close(); if (P.style.display === 'flex') closePlayer();
  $('.tab[data-v="vLib"]').click(); $('#librarySearch').value = ''; drawLibrary(ev.path);
};
function impState(src) {
  const j = JOBS_NOW.filter(x => x.kind !== 'export' && x.src === src).pop();
  if (j && ['counting', 'copying'].includes(j.state)) return { state: 'copying', pct: j.total ? Math.round(j.done / j.total * 100) : 0 };
  if (j && j.state === 'error') return { state: 'error', msg: j.error };
  const x = JOBS_NOW.filter(y => y.kind === 'export' && y.for_src === src).pop();   // merged videos being made
  if (x && ['queued', 'preparing', 'exporting'].includes(x.state)) return { state: 'copying', merging: true, pct: Math.round(x.done) };
  const checked = copyChecks.get(src);
  const saved = (checked && LIB.find(ev => ev.path === checked.dest)) || savedCopy(src) ||
    (j?.state === 'done' && LIB.find(ev => ev.path === j.dest));
  if (saved) return { state: 'done', name: saved.name, dest: saved.path };
  return { state: 'idle' };
}
function impLabel(s) {
  return s.state === 'copying' ? `${s.merging ? 'Merging' : 'Copying'} ${s.pct}%` : s.state === 'done' ? 'Check saved copy' : s.state === 'error' ? '⚠ Retry import' : '⤓ Import';
}
function updateImpButtons() {
  document.querySelectorAll('[data-uimp]').forEach(b => {
    const s = impState(b.dataset.uimp);
    b.textContent = impLabel(s);
    b.classList.toggle('pri', s.state === 'idle' || s.state === 'error');
    const row = b.closest('.uitem');
    const checked = copyChecks.get(b.dataset.uimp);
    const verified = checked?.label === 'Verified' && checked.dest === s.dest;
    b.classList.toggle('ok', verified);
    if (row) {
      const label = row.querySelector('.copy-state');
      label.textContent = ({idle:'Not imported', copying:s.merging ? 'Merging videos' : 'Importing',
        error:'Import failed', done:checked?.label || 'Saved · verify copy'})[s.state];
      label.classList.toggle('verified', verified);
      label.classList.toggle('failed', label.textContent.includes('failed'));
      row.querySelector('[data-udel]').disabled = s.state === 'copying';
    }
    b.disabled = s.state === 'copying';
    b.title = s.state === 'done' ? `Compare with "${s.name}"` : s.state === 'error' ? s.msg : 'Copy this event to your library';
  });
  const pi = $('#pimp');
  if (pi) { pi.style.display = cur && cur.usbPath && P.style.display === 'flex' ? '' : 'none'; if (cur && cur.usbPath) pi.dataset.uimp = cur.usbPath; }
}
function markPlaying(path) {
  document.querySelectorAll('.uitem').forEach(d => d.classList.toggle('playing', d.dataset.upath === path));
}

let pollH = null, seenDone = new Set();
async function pollJobs() {
  clearTimeout(pollH);
  const jobs = await api('/api/jobs');
  clearTimeout(pollH);
  JOBS_NOW = jobs;
  const active = jobs.filter(j => !['done', 'error'].includes(j.state)).length;
  $('#activeCount').textContent = active ? ' (' + active + ')' : '';
  $('#jobs').innerHTML = jobs.length ? jobs.slice().reverse().map(j => {
    const pct = j.total ? Math.round(j.done / j.total * 100) : 0;
    const exp = j.kind === 'export';
    const st = j.state === 'done' ? (exp ? `✅ Exported ${j.files} video${j.files > 1 ? 's' : ''} to ${esc(j.dest)}` : `✅ Done · ${j.files} files · ${MB(j.total)}`)
      : j.state === 'queued' ? 'Queued' : j.state === 'error' ? `❌ ${esc(j.error)}` : j.state === 'counting' || j.state === 'preparing' ? 'Preparing…'
      : exp ? `Exporting ${esc(j.step || '')} ${pct}%` : `Copying ${pct}% · ${MB(j.done)} of ${MB(j.total)}`;
    const busy = j.state === 'copying' || j.state === 'exporting';
    return `<div class="job"><b>${exp ? '⤓ Export: ' : '⤒ Import: '}${esc(j.name)}</b><div class="muted">${esc(j.src)}</div><div>${st}</div>${j.warning ? `<div>${esc(j.warning)}</div>` : ''}${busy ? `<div class="bar"><i style="width:${pct}%"></i></div>` : ''}</div>`;
  }).join('') : 'No imports or exports yet.';
  let fresh = false;
  jobs.forEach(j => { if (j.state === 'done' && !seenDone.has(j.id)) { seenDone.add(j.id); fresh = true; } });
  if (fresh) await loadLib(selLib?.path);
  for (const j of jobs) {
    if (!reviewJobs.has(j.id)) continue;
    if (j.state === 'error') { reviewJobs.delete(j.id); toast(j.error, 7000); }
    else if (j.state === 'done' && !verifyDialog.open) {
      reviewJobs.delete(j.id); reviewCopy(j.src, j.dest);
    }
  }
  updateImpButtons();
  clearTimeout(pollH);
  if (reviewJobs.size || active) pollH = setTimeout(pollJobs, 1500);
}

// ---------------------------------------------------------------- player
// Seamless playback: two "decks" of 4 videos. While one plays, the next 1-minute clip
// is loaded in the other, then they swap at the end. The timeline covers the whole event.
const CAMS = [['front', 'Front'], ['back', 'Rear'], ['left_repeater', 'Left side'], ['right_repeater', 'Right side']];
const P = $('#player'), grid = $('#grid'), clock = $('#clock'), bplay = $('#bplay'), segsel = $('#segsel'), speed = $('#speed');
const tl = $('#tl'), tlSegs = $('#tlSegs'), tlHead = $('#tlHead'), tlHover = $('#tlHover');
const decks = [0, 1].map(() => ({ vids: {}, seg: -1, ready: false, token: 0 }));
const cells = {};
CAMS.forEach(([cam, label]) => {
  const cell = document.createElement('div'); cell.className = 'cell';
  cell.innerHTML = `<span class="lbl">${label}</span><div class="miss"></div>`;
  decks.forEach(d => {
    const v = document.createElement('video'); v.muted = true; v.playsInline = true; v.preload = 'auto';
    v.addEventListener('ended', () => { const a = A(); if (a.vids[cam] === v && mOf(a) === v && playing) advance(); });
    cell.insertBefore(v, cell.firstChild); d.vids[cam] = v;
  });
  cell.onclick = () => { const solo = grid.classList.contains('solo') && cell.classList.contains('big'); grid.querySelectorAll('.cell').forEach(c => c.classList.remove('big')); if (solo) grid.classList.remove('solo'); else { cell.classList.add('big'); grid.classList.add('solo'); } };
  cells[cam] = cell; grid.appendChild(cell);
});
let cur = null, active = 0, playing = false, durs = [], advancing = false, dragging = false, T0 = 0, T1 = 1;
const A = () => decks[active], B = () => decks[1 - active];
const camKeys = CAMS.map(c => c[0]);
const mOf = d => { const s = cur && cur.segs[d.seg]; if (!s) return null; const k = s.cams.front ? 'front' : camKeys.find(c => s.cams[c]); return k ? d.vids[k] : null; };
const sMs = i => segDate(cur.segs[i].start).getTime();
const sDur = i => durs[i] || 60;
const pct = ms => (ms - T0) / (T1 - T0) * 100;
const hasSrc = v => !!v.getAttribute('src');
const optLabel = (s, i) => `Clip ${i + 1}/${cur.segs.length} · ${fmtT(segDate(s.start))}${s.sub ? ' · ' + esc(s.sub) : ''}`;

function layout() {
  const L = cur.segs.length - 1;
  T0 = sMs(0); T1 = Math.max(sMs(L) + sDur(L) * 1000, T0 + 1000);
  tlSegs.innerHTML = cur.segs.map((s, i) => `<div class="tseg${i === A().seg ? ' on' : ''}${PSEL.has(i) ? ' picked' : ''}" style="left:${pct(sMs(i))}%;width:${Math.max(pct(sMs(i) + sDur(i) * 1000) - pct(sMs(i)), 0.2)}%"></div>`).join('') +
    (cur.eventTimes || []).map(t => `<div class="tev" style="left:${pct(t)}%" title="Event at ${fmtT(new Date(t))}"></div>`).join('');
  $('#tlStart').textContent = fmtT(new Date(T0)); $('#tlEnd').textContent = fmtT(new Date(T1));
}
function showActive() {
  const s = cur.segs[A().seg];
  decks.forEach((d, k) => Object.values(d.vids).forEach(v => v.style.visibility = (k === active && hasSrc(v)) ? 'visible' : 'hidden'));
  camKeys.forEach(c => { const m = cells[c].querySelector('.miss'); const has = s && s.cams[c]; m.style.display = has ? 'none' : 'flex'; m.textContent = has ? '' : 'No recording from this camera'; });
}
function loadDeck(d, i, at, onReady) {
  const tok = ++d.token; d.seg = i; d.ready = false;
  const s = cur.segs[i];
  camKeys.forEach(cam => {
    const v = d.vids[cam]; v.pause();
    if (s.cams[cam]) v.src = media(s.cams[cam]); else { v.removeAttribute('src'); v.load(); }
    v.defaultPlaybackRate = v.playbackRate = +speed.value;
  });
  const m = mOf(d); if (!m) return;
  m.addEventListener('loadedmetadata', () => {
    if (tok !== d.token) return;
    durs[i] = m.duration;
    const t = Math.max(0, Math.min(at, m.duration - 0.3));
    Object.values(d.vids).forEach(v => { if (hasSrc(v)) { v.playbackRate = +speed.value; v.currentTime = t; } });
    d.ready = true; layout(); if (onReady) onReady();
  }, { once: true });
}
const playDeck = d => Object.values(d.vids).forEach(v => { if (hasSrc(v)) v.play().catch(() => {}); });
const pauseDeck = d => Object.values(d.vids).forEach(v => v.pause());
const releaseDeck = d => { d.token++; d.seg = -1; d.ready = false; Object.values(d.vids).forEach(v => { v.pause(); v.removeAttribute('src'); v.load(); }); };

function goto(i, at = 0) {
  advancing = false;
  if (B().seg === i && B().ready && at < 0.5) return swapToNext();
  pauseDeck(A());
  segsel.value = i;
  loadDeck(A(), i, at, () => { showActive(); if (playing) playDeck(A()); setTimeout(preloadNext, 200); tick(); });
}
function preloadNext() { if (P.style.display !== 'flex') return; const n = A().seg + 1; if (n < cur.segs.length && B().seg !== n) loadDeck(B(), n, 0); }
function swapToNext() {
  const old = A(); active = 1 - active;
  Object.values(A().vids).forEach(v => { if (hasSrc(v)) v.currentTime = 0; });
  if (playing) playDeck(A());
  showActive(); pauseDeck(old);
  segsel.value = A().seg; layout(); advancing = false;
  setTimeout(preloadNext, 300);
}
function advance() {
  if (advancing) return;
  const n = A().seg + 1;
  if (n >= cur.segs.length) { pauseDeck(A()); return setPlaying(false); }
  advancing = true;
  if (B().seg === n && B().ready) swapToNext(); else goto(n, 0);
}
function curWall() { const m = mOf(A()); return m ? sMs(A().seg) + m.currentTime * 1000 : T0; }
function tick() {
  const d = A(), m = mOf(d); if (!m || d.seg < 0) return;
  const wall = sMs(d.seg) + m.currentTime * 1000;
  if (!dragging) tlHead.style.left = pct(wall) + '%';
  clock.textContent = `${fmtT(new Date(wall))} · clip ${d.seg + 1}/${cur.segs.length}`;
  Object.values(d.vids).forEach(v => { if (v !== m && hasSrc(v) && v.readyState > 1 && !v.seeking && Math.abs(v.currentTime - m.currentTime) > 0.3) v.currentTime = m.currentTime; });
  if (playing && d.ready && m.duration && m.currentTime >= m.duration - 0.06) advance();
}
function loop() { if (P.style.display === 'flex') { tick(); requestAnimationFrame(loop); } }
function seekWall(ms) {
  let i = 0; cur.segs.forEach((s, k) => { if (sMs(k) <= ms) i = k; });
  let off = (ms - sMs(i)) / 1000;
  if (off > sDur(i)) { if (i < cur.segs.length - 1) { i++; off = 0; } else off = sDur(i) - 0.5; }
  off = Math.max(0, off);
  if (i === A().seg && A().ready) Object.values(A().vids).forEach(v => { if (hasSrc(v)) v.currentTime = off; });
  else goto(i, off);
}
const msAt = e => { const r = tl.getBoundingClientRect(); return T0 + Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * (T1 - T0); };
// ---- clip selection in the player: Ctrl/⌘-click or Shift-click the timeline, or Mark start / Mark end
const PSEL = new Set(); let pselLast = null, markA = null;
const segAt = ms => { let i = 0; cur.segs.forEach((s, k) => { if (sMs(k) <= ms) i = k; }); return i; };
function setPSel(a, b) { PSEL.clear(); for (let k = Math.min(a, b); k <= Math.max(a, b); k++) PSEL.add(k); pselLast = b; showPSel(); }
function showPSel() {
  const sel = [...PSEL].sort((a, b) => a - b).map(i => cur.segs[i]).filter(Boolean);
  $('#pSel').style.display = sel.length ? 'inline-flex' : 'none';
  $('#pSelTxt').innerHTML = sel.length ? `<b>${plural(sel.length, 'clip')}</b> · ${MB(sel.reduce((t, s) => t + (s.size || 0), 0))} · ${fmtT(segDate(sel[0].start))}–${fmtT(new Date(segDate(sel[sel.length - 1].start).getTime() + 60000))}` : '';
  layout();
}
$('#bmarkA').onclick = () => { markA = A().seg; setPSel(markA, markA); toast('Start marked. Play or skip ahead, then press Mark end.'); };
$('#bmarkB').onclick = () => { setPSel(markA ?? A().seg, A().seg); };
$('#pSelClear').onclick = () => { PSEL.clear(); markA = null; showPSel(); };
$('#pSelDel').onclick = async () => {
  const idx = [...PSEL].sort((a, b) => a - b); if (!idx.length) return;
  const sel = idx.map(i => cur.segs[i]), keepAt = idx[0];
  const wasPlaying = playing; pauseAll(); decks.forEach(releaseDeck);          // let go of the files first
  if (await del(sel.flatMap(s => Object.values(s.cams)), `${plural(sel.length, 'clip')} (${fmtT(segDate(sel[0].start))} → ${fmtT(segDate(sel[sel.length - 1].start))}, all cameras)`)) {
    idx.reverse().forEach(i => { cur.segs.splice(i, 1); durs.splice(i, 1); });
    PSEL.clear(); markA = null; if (cur.onDeleted) cur.onDeleted();
    if (!cur.segs.length) return closePlayer();
    segsel.innerHTML = cur.segs.map((s, i) => `<option value="${i}">${optLabel(s, i)}</option>`).join('');
    showPSel(); setPlaying(wasPlaying); goto(Math.min(keepAt, cur.segs.length - 1));
  } else { setPlaying(wasPlaying); goto(A().seg >= 0 ? A().seg : keepAt); }
};
tl.addEventListener('mousedown', e => {
  if (e.ctrlKey || e.metaKey || e.shiftKey) {                 // select instead of seek
    const i = segAt(msAt(e));
    if (e.shiftKey && pselLast !== null) { const a = pselLast; PSEL.clear(); for (let k = Math.min(a, i); k <= Math.max(a, i); k++) PSEL.add(k); }
    else { PSEL.has(i) ? PSEL.delete(i) : PSEL.add(i); pselLast = i; }
    showPSel(); e.preventDefault(); return;
  }
  dragging = true; tlHead.style.left = pct(msAt(e)) + '%';
});
window.addEventListener('mousemove', e => {
  if (P.style.display !== 'flex') return;
  const r = tl.getBoundingClientRect();
  const over = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top - 8 && e.clientY <= r.bottom + 8;
  if (over || dragging) { const ms = msAt(e); tlHover.style.display = 'block'; tlHover.style.left = pct(ms) + '%'; tlHover.textContent = fmtT(new Date(ms)); }
  else tlHover.style.display = 'none';
  if (dragging) tlHead.style.left = pct(msAt(e)) + '%';
});
window.addEventListener('mouseup', e => { if (!dragging) return; dragging = false; seekWall(msAt(e)); });

function openPlayer(item, idx, at, autoplay) {
  cur = item;
  if (!cur.segs.length) return alert('No Tesla clips in this event.');
  if (!cur.eventTimes) cur.eventTimes = cur.eventTs ? [new Date(cur.eventTs).getTime()] : [];
  durs = cur.segs.map(() => null); decks.forEach(releaseDeck); active = 0;
  PSEL.clear(); pselLast = null; markA = null; $('#pSel').style.display = 'none';
  $('#ptitle').innerHTML = `<b>${esc(item.title)}</b>`;
  segsel.innerHTML = cur.segs.map((s, i) => `<option value="${i}">${optLabel(s, i)}</option>`).join('');
  $('#bev').style.display = cur.eventTimes.length ? '' : 'none';
  const wasOpen = P.style.display === 'flex';
  P.style.display = 'flex';
  setFloat(!!item.floating && localStorage.getItem('playerFull') !== '1');
  if (usbMap) usbMap.closePopup();
  setPlaying(!!autoplay); layout(); if (!wasOpen) requestAnimationFrame(loop);
  if (idx == null) goEvent(); else goto(idx, at || 0);
}

// ---- floating mini-player: drag anywhere over the map, snap to corners / middle, resize from the corner
const snapHint = $('#snapHint');
const area = () => { const m = $('#usbMap').getBoundingClientRect(); return m.width ? m : { left: 0, top: 52, right: innerWidth, bottom: innerHeight, width: innerWidth, height: innerHeight - 52 }; };
const PAD = 12;
function snapRect(where, w, h) {
  const a = area();
  const L = a.left + PAD, R = a.right - w - PAD, T = a.top + PAD, B = a.bottom - h - PAD;
  return { tl: [L, T], tr: [R, T], bl: [L, B], br: [R, B], c: [a.left + (a.width - w) / 2, a.top + (a.height - h) / 2] }[where];
}
function placeFloat(x, y, w, h, animate) {
  const a = area();
  w = Math.min(w, a.width - 2 * PAD); h = Math.min(h, a.height - 2 * PAD);
  x = Math.min(Math.max(x, a.left + 4), a.right - w - 4); y = Math.min(Math.max(y, a.top + 4), a.bottom - h - 4);
  P.classList.toggle('snapping', !!animate);
  Object.assign(P.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
  if (animate) setTimeout(() => P.classList.remove('snapping'), 180);
}
function saveFloat() {
  const r = P.getBoundingClientRect(), a = area();
  localStorage.setItem('floatPos', JSON.stringify({ fx: (r.left - a.left) / a.width, fy: (r.top - a.top) / a.height, w: r.width, h: r.height }));
}
function setFloat(on) {
  P.classList.toggle('float', on);
  $('#pmode').textContent = on ? '⛶ Full screen' : '❐ Float';
  $('#pmode').style.display = cur && cur.floating ? '' : 'none';
  if (!on) { ['left', 'top', 'width', 'height'].forEach(k => P.style[k] = ''); return; }
  const a = area();
  let s = null; try { s = JSON.parse(localStorage.getItem('floatPos')); } catch {}
  const w = s ? s.w : Math.max(420, Math.min(640, a.width * 0.48)), h = s ? s.h : Math.max(320, w * 0.78);
  if (s) placeFloat(a.left + s.fx * a.width, a.top + s.fy * a.height, w, h); else { const [x, y] = snapRect('br', w, h); placeFloat(x, y, w, h); }
}
$('#pmode').onclick = () => {
  const goFull = P.classList.contains('float');
  localStorage.setItem('playerFull', goFull ? '1' : '0'); setFloat(!goFull);
};
$('#pdock').addEventListener('click', e => {
  const b = e.target.closest('[data-snap]'); if (!b) return;
  const r = P.getBoundingClientRect(), [x, y] = snapRect(b.dataset.snap, r.width, r.height);
  placeFloat(x, y, r.width, r.height, true); setTimeout(saveFloat, 200);
});
// which snap spot (if any) is the window close to while dragging
function nearSnap(x, y, w, h) {
  let best = null, bd = 70;
  for (const k of ['tl', 'tr', 'bl', 'br', 'c']) { const [sx, sy] = snapRect(k, w, h); const d = Math.hypot(sx - x, sy - y); if (d < bd) { bd = d; best = k; } }
  return best;
}
let fdrag = null;
$('#ptop').addEventListener('mousedown', e => {
  if (!P.classList.contains('float') || e.target.closest('button, .x')) return;
  const r = P.getBoundingClientRect(); fdrag = { dx: e.clientX - r.left, dy: e.clientY - r.top, w: r.width, h: r.height, snap: null };
  P.classList.add('dragging'); e.preventDefault();
});
window.addEventListener('mousemove', e => {
  if (!fdrag) return;
  placeFloat(e.clientX - fdrag.dx, e.clientY - fdrag.dy, fdrag.w, fdrag.h);
  const r = P.getBoundingClientRect(); fdrag.snap = nearSnap(r.left, r.top, r.width, r.height);
  if (fdrag.snap) { const [sx, sy] = snapRect(fdrag.snap, r.width, r.height); Object.assign(snapHint.style, { display: 'block', left: sx + 'px', top: sy + 'px', width: r.width + 'px', height: r.height + 'px' }); }
  else snapHint.style.display = 'none';
});
window.addEventListener('mouseup', () => {
  if (!fdrag) return;
  P.classList.remove('dragging'); snapHint.style.display = 'none';
  if (fdrag.snap) { const r = P.getBoundingClientRect(), [x, y] = snapRect(fdrag.snap, r.width, r.height); placeFloat(x, y, r.width, r.height, true); }
  fdrag = null; setTimeout(saveFloat, 200);
});
new ResizeObserver(() => { if (P.classList.contains('float') && !fdrag && P.style.display === 'flex') saveFloat(); }).observe(P);
window.addEventListener('resize', () => { if (P.classList.contains('float')) { const r = P.getBoundingClientRect(); placeFloat(r.left, r.top, r.width, r.height); } });
function evSegment() { const t = new Date(cur.eventTs).getTime(); let i = 0; cur.segs.forEach((s, k) => { if (sMs(k) <= t) i = k; }); return i; }
function goEvent() {
  if (!cur.eventTs) return goto(0, 0);
  const i = evSegment(); goto(i, Math.max(0, (new Date(cur.eventTs) - sMs(i)) / 1000 - 10));
}
function playAll() { setPlaying(true); playDeck(A()); }
function pauseAll() { decks.forEach(pauseDeck); setPlaying(false); }
function setPlaying(p) { playing = p; bplay.textContent = p ? '❚❚ Pause' : '▶ Play'; }
function closePlayer() { pauseAll(); decks.forEach(releaseDeck); P.style.display = 'none'; markPlaying(null); $('#pimp').style.display = 'none'; grid.classList.remove('solo'); $('#expDlg').style.display = 'none'; }
bplay.onclick = () => playing ? pauseAll() : playAll();
$('#bback').onclick = () => seekWall(curWall() - 5000);
$('#bfwd').onclick = () => seekWall(curWall() + 5000);
$('#bprev').onclick = () => { if (A().seg > 0) goto(A().seg - 1); };
$('#bnext').onclick = () => { if (A().seg < cur.segs.length - 1) goto(A().seg + 1); };
$('#bev').onclick = goEvent;
segsel.onchange = () => goto(+segsel.value);
speed.onchange = () => decks.forEach(d => Object.values(d.vids).forEach(v => v.defaultPlaybackRate = v.playbackRate = +speed.value));
$('#pclose').onclick = closePlayer;
$('#bdelseg').onclick = async () => {
  const idx = A().seg, s = cur.segs[idx];
  const wasPlaying = playing; pauseAll(); decks.forEach(releaseDeck);      // release the files first
  if (await del(Object.values(s.cams), `the ${fmtT(segDate(s.start))} clip (all cameras)`)) {
    cur.segs.splice(idx, 1); durs.splice(idx, 1); if (cur.onDeleted) cur.onDeleted();
    if (!cur.segs.length) return closePlayer();
    segsel.innerHTML = cur.segs.map((s, i) => `<option value="${i}">${optLabel(s, i)}</option>`).join('');
    layout(); setPlaying(wasPlaying); goto(Math.min(idx, cur.segs.length - 1));
  } else { setPlaying(wasPlaying); goto(idx); }
};

// ---- export dialog
const expDlg = $('#expDlg');
$('#bexp').onclick = () => {
  if (!HAS_FFMPEG) return toast('Install FFmpeg to export video. On macOS, use brew install ffmpeg.', 7000);
  const opts = cur.segs.map((s, i) => `<option value="${i}">${optLabel(s, i)}</option>`).join('');
  $('#expFrom').innerHTML = opts; $('#expTo').innerHTML = opts;
  const selection = [...PSEL].sort((a, b) => a - b);
  const continuous = selection.length && selection.at(-1) - selection[0] + 1 === selection.length;
  $('#expFrom').value = continuous ? selection[0] : 0;
  $('#expTo').value = continuous ? selection.at(-1) : cur.segs.length - 1;
  $('#expStatus').textContent = ''; $('#expGo').disabled = false;
  expDlg.style.display = 'flex';
};
$('#expClose').onclick = () => expDlg.style.display = 'none';
$('#expGo').onclick = async () => {
  let a = +$('#expFrom').value, b = +$('#expTo').value; if (a > b) [a, b] = [b, a];
  const sep = $('#expSep').checked, gridOn = $('#expGrid').checked;
  if (!sep && !gridOn) return $('#expStatus').textContent = 'Tick at least one option.';
  try {
    $('#expGo').disabled = true;
    const job = await api('/api/export', { segs: cur.segs.slice(a, b + 1).map(s => ({ start: s.start, cams: s.cams })),
      outDir: cur.outDir, title: cur.exportTitle || cur.title, separate: sep, grid: gridOn });
    pollJobs(); watchExport(job.id);
  } catch (e) { $('#expStatus').textContent = '❌ ' + e.message; $('#expGo').disabled = false; }
};
async function watchExport(id) {
  const j = (await api('/api/jobs')).find(x => x.id === id); if (!j) return;
  const st = $('#expStatus');
  if (j.state === 'done') {
    st.innerHTML = `✅ Saved ${j.files} file${j.files > 1 ? 's' : ''}. ${esc(j.warning || '')} <a href="#" id="expOpen">Open folder</a>`;
    $('#expOpen').onclick = ev => { ev.preventDefault(); api('/api/reveal', { path: j.outputs[0] || j.dest }); };
    $('#expGo').disabled = false; pollJobs(); return;
  }
  if (j.state === 'error') { st.textContent = '❌ ' + j.error; $('#expGo').disabled = false; return; }
  if (j.state === 'queued') st.textContent = 'Queued behind another export…';
  else st.textContent = `${j.state === 'preparing' ? 'Preparing…' : 'Exporting ' + (j.step || '')} ${Math.round(j.done)}%`;
  setTimeout(() => watchExport(id), 1000);
}

document.addEventListener('keydown', ev => {
  if (verifyDialog.open || P.style.display !== 'flex' || ev.target.tagName === 'INPUT' || ev.target.tagName === 'SELECT') return;
  if (ev.key === 'Escape') { if (expDlg.style.display === 'flex') expDlg.style.display = 'none'; else closePlayer(); }
  else if (ev.key === ' ') { ev.preventDefault(); playing ? pauseAll() : playAll(); }
  else if (ev.key === 'ArrowLeft') seekWall(curWall() - 5000);
  else if (ev.key === 'ArrowRight') seekWall(curWall() + 5000);
  else if (ev.key === 'i' || ev.key === 'I') $('#bmarkA').click();
  else if (ev.key === 'o' || ev.key === 'O') $('#bmarkB').click();
  else if (ev.key === 'Delete' && PSEL.size) $('#pSelDel').click();
  else if (ev.key === 'ArrowUp') $('#bprev').click();
  else if (ev.key === 'ArrowDown') $('#bnext').click();
});

loadLib();
pollJobs().catch(() => {});
// tell the app this window is still open (the .exe quits a couple of minutes after the last window closes)
fetch('/api/ping'); setInterval(() => fetch('/api/ping').catch(() => {}), 20000);
// if the app was updated (a newer version took over), reload this window onto it
let MY_VERSION = null;
async function checkVersion() {
  try {
    const v = (await (await fetch('/api/version')).json()).version;
    if (MY_VERSION === null) MY_VERSION = v;
    else if (v !== MY_VERSION && !(P.style.display === 'flex' && playing)) return location.reload();
  } catch {}
  setTimeout(checkVersion, 5000);
}
checkVersion();
