const year = document.getElementById('year');
const file = document.getElementById('file');
const parse = document.getElementById('parse');
const cancel = document.getElementById('cancel');
const save = document.getElementById('save');
const status = document.getElementById('status');
let user, catalog, entries, worker;
let busy = false;

function clearPreview() {
  entries = null;
  document.getElementById('preview').hidden = true;
  document.getElementById('course-preview-tabs').replaceChildren();
  document.getElementById('course-preview-grid').replaceChildren();
  closeCourseSlot();
  save.disabled = true;
}

function updateControls() {
  const allowed = catalog && (!catalog.total || user.is_admin);
  year.disabled = busy;
  file.disabled = busy || !allowed;
  parse.disabled = busy || !allowed || !file.files.length;
  cancel.disabled = !worker;
  cancel.hidden = !worker;
  parse.textContent = worker ? '解析中…' : '読み込む';
  save.disabled = busy || !allowed || !entries;
}

async function loadCatalog() {
  clearPreview();
  catalog = null;
  busy = true;
  status.textContent = '登録状況を確認中…';
  updateControls();
  try {
    catalog = await api(`/api/courses/${year.value}`);
    document.getElementById('catalog-status').textContent = catalog.total
      ? `${year.value}年度: ${catalog.total}件登録済み${user.is_admin ? '（再取り込み可能）' : '（更新は管理者のみ）'}`
      : `${year.value}年度: 未登録`;
    status.textContent = '';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    busy = false;
    updateControls();
  }
}

function parseCsv(text) {
  const rows = [];
  let row = [], field = '', quoted = false, closed = false;
  text = text.replace(/^\uFEFF/, '');
  for (let index = 0; index < text.length; index++) {
    const char = text[index];
    if (quoted) {
      if (char === '"' && text[index + 1] === '"') { field += '"'; index++; }
      else if (char === '"') { quoted = false; closed = true; }
      else field += char;
    } else if (char === '"' && !field && !closed) quoted = true;
    else if (char === ',' || char === '\n' || char === '\r') {
      row.push(field); field = ''; closed = false;
      if (char !== ',') {
        if (row.some(value => value !== '')) rows.push(row);
        row = [];
        if (char === '\r' && text[index + 1] === '\n') index++;
      }
    } else if (closed || char === '"') throw new Error('CSVの引用符が不正です');
    else field += char;
  }
  if (quoted) throw new Error('CSVの引用符が閉じていません');
  row.push(field);
  if (row.some(value => value !== '')) rows.push(row);
  if (JSON.stringify(rows.shift()) !== JSON.stringify(['授業名', '学期', '曜日', '限'])) throw new Error('CSVのヘッダーが一致しません');
  return rows.map((row, index) => {
    const [subject_name, quarter, day, period] = row;
    if (row.length !== 4 || !/^[1-4]$/.test(quarter) || !/^[1-5]$/.test(period) || !Object.values(DAY_NAMES).includes(day)) throw new Error(`CSV ${index + 2}行目が不正です`);
    return { subject_name, quarter: Number(quarter), day: Number(Object.keys(DAY_NAMES).find(key => DAY_NAMES[key] === day)), period: Number(period) };
  });
}

function closeCourseSlot() {
  document.getElementById('course-slot-details').hidden = true;
  document.getElementById('course-slot-names').replaceChildren();
  document.querySelectorAll('#course-preview-grid button[aria-expanded="true"]').forEach(button => button.setAttribute('aria-expanded', 'false'));
}

function renderCourseQuarter(quarter) {
  closeCourseSlot();
  for (const button of document.querySelectorAll('#course-preview-tabs button')) {
    const active = Number(button.dataset.quarter) === quarter;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }
  const table = document.createElement('table');
  table.className = 'timetable course-preview-table';
  table.createTHead().insertRow().innerHTML = '<th class="corner" scope="col">時限</th>' + Object.values(DAY_NAMES).map(day => `<th scope="col">${esc(day)}</th>`).join('');
  const body = table.createTBody();
  for (let period = 1; period <= 5; period++) {
    const row = body.insertRow();
    row.innerHTML = `<th class="period" scope="row">${period}限</th>`;
    for (let day = 1; day <= 6; day++) {
      const cell = row.insertCell();
      const names = entries.filter(entry => entry.quarter === quarter && entry.day === day && entry.period === period).map(entry => entry.subject_name);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'course-slot';
      if (names.length) {
        const count = document.createElement('strong');
        count.textContent = names.length;
        const unit = document.createElement('span');
        unit.textContent = '科目';
        button.append(count, unit);
      } else {
        button.textContent = '—';
      }
      button.disabled = !names.length;
      button.setAttribute('aria-label', `${quarter}Q ${DAY_NAMES[day]}曜 ${period}限 ${names.length}科目`);
      button.setAttribute('aria-expanded', 'false');
      button.setAttribute('aria-controls', 'course-slot-details');
      button.onclick = () => {
        const wasOpen = button.getAttribute('aria-expanded') === 'true';
        closeCourseSlot();
        if (wasOpen) return;
        button.setAttribute('aria-expanded', 'true');
        document.getElementById('course-slot-title').textContent = `${quarter}Q・${DAY_NAMES[day]}曜日 ${period}限（${names.length}科目）`;
        document.getElementById('course-slot-names').replaceChildren(...names.map(name => {
          const item = document.createElement('li');
          item.textContent = name;
          return item;
        }));
        document.getElementById('course-slot-details').hidden = false;
      };
      cell.appendChild(button);
    }
  }
  document.getElementById('course-preview-grid').replaceChildren(table);
}

document.getElementById('course-slot-close').onclick = () => {
  const selected = document.querySelector('#course-preview-grid button[aria-expanded="true"]');
  closeCourseSlot();
  selected?.focus();
};

function showPreview(data, skipped = {}) {
  const unique = new Map();
  for (const entry of data) {
    entry.subject_name = entry.subject_name.trim();
    if (!entry.subject_name || [...entry.subject_name].length > 255) throw new Error('科目名は1〜255文字で指定してください');
    unique.set(JSON.stringify([entry.quarter, entry.day, entry.period, entry.subject_name]), entry);
  }
  if (!unique.size || unique.size > 10000) throw new Error('授業件数は1〜10000件で指定してください');
  entries = [...unique.values()];
  document.getElementById('summary').textContent = `${year.value}年度・${entries.length}件（${[1,2,3,4].map(q => `${q}Q: ${entries.filter(e => e.quarter === q).length}件`).join(' / ')}）` + (Object.keys(skipped).length ? ` ／ 除外: ${Object.entries(skipped).map(([key, count]) => `${key} ${count}件`).join('、')}` : '');
  const tabs = document.getElementById('course-preview-tabs');
  tabs.replaceChildren(...[1, 2, 3, 4].map(quarter => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.quarter = quarter;
    button.textContent = `${quarter}Q（${entries.filter(entry => entry.quarter === quarter).length}件）`;
    button.onclick = () => renderCourseQuarter(quarter);
    return button;
  }));
  renderCourseQuarter(Math.min(...entries.map(entry => entry.quarter)));
  document.getElementById('preview').hidden = false;
  status.textContent = '内容を確認して登録してください。';
}

function finish() {
  worker?.terminate();
  worker = null;
  busy = false;
  updateControls();
}

parse.onclick = async () => {
  clearPreview();
  const selected = file.files[0];
  if (!selected || selected.size >= 20 * 1024 * 1024) { status.textContent = '20MB未満のPDFまたはCSVを選択してください。'; return; }
  busy = true;
  status.textContent = 'ファイルを読み込み中…';
  updateControls();
  try {
    if (/\.csv$/i.test(selected.name)) {
      showPreview(parseCsv(await selected.text()));
      finish();
    } else if (/\.pdf$/i.test(selected.name)) {
      const bytes = await selected.arrayBuffer();
      worker = new Worker('/course-parser/worker.js');
      worker.onmessage = ({data}) => {
        if (data.type === 'status') { status.textContent = data.message; return; }
        try {
          if (data.type === 'error') throw new Error(data.message);
          showPreview(data.entries, data.skipped);
        } catch (error) { status.textContent = `読み込み失敗: ${error.message}`; }
        finish();
      };
      worker.onerror = event => { status.textContent = `解析失敗: ${event.message}`; finish(); };
      worker.postMessage({bytes}, [bytes]);
      updateControls();
    } else throw new Error('PDFまたはCSVを選択してください');
  } catch (error) { status.textContent = `読み込み失敗: ${error.message}`; finish(); }
};
cancel.onclick = () => { clearPreview(); finish(); status.textContent = '中止しました。'; };
file.onchange = () => { clearPreview(); status.textContent = ''; updateControls(); };
year.onchange = loadCatalog;
save.onclick = async () => {
  if (!entries || !confirm(`${year.value}年度の授業マスタを${catalog.total ? '上書き' : '登録'}しますか？`)) return;
  busy = true;
  status.textContent = '登録中…';
  updateControls();
  try {
    const result = await api(`/api/courses/${year.value}`, {method: 'PUT', body: {entries, replace: catalog.total > 0}});
    await loadCatalog();
    status.textContent = `${result.total}件登録しました。`;
  } catch (error) { status.textContent = `登録失敗: ${error.message}`; }
  finally { busy = false; updateControls(); }
};

(async () => {
  user = await renderChrome('courses');
  if (!user || !window.passwordSet) { location.href = '/login.html'; return; }
  try {
    const {quarters} = await api('/api/quarters');
    for (const value of [...new Set(quarters.map(q => q.year))].sort((a,b) => b-a)) year.add(new Option(`${value}年度`, value));
    const requested = new URLSearchParams(location.search).get('year');
    const active = quarters.find(q => q.is_active)?.year;
    if (requested && [...year.options].some(option => option.value === requested)) year.value = requested;
    else if (active) year.value = active;
    await loadCatalog();
  } catch (error) { status.textContent = error.message; }
})();
