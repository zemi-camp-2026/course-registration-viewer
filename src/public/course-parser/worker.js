const runtime = 'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/';
const status = message => postMessage({ type: 'status', message });

self.onmessage = async ({ data }) => {
  try {
    status('Python環境を準備中…');
    importScripts(runtime + 'pyodide.js');
    const pyodide = await loadPyodide({ indexURL: runtime });
    await pyodide.loadPackage(['micropip', 'cryptography', 'charset-normalizer', 'pillow']);
    await pyodide.runPythonAsync(`
import micropip
await micropip.install(['pdfminer.six==20251107', 'pdfplumber==0.11.8'], deps=False)
`);
    const response = await fetch('/course-parser/pdf_to_courses_csv.py');
    if (!response.ok) throw new Error('解析スクリプトを取得できません');
    pyodide.FS.writeFile('/tmp/pdf_to_courses_csv.py', await response.text());
    pyodide.FS.writeFile('/tmp/input.pdf', new Uint8Array(data.bytes));
    status('PDFを解析中…');
    const serialized = await pyodide.runPythonAsync(`
import sys, json
sys.path.insert(0, '/tmp')
import pdf_to_courses_csv as parser
entries = parser.fill_blank_terms(parser.extract_entries('/tmp/input.pdf'))
courses, skipped = parser.build_course_list(entries, parser.TARGET_DEPTS, parser.EXCLUDE_PREFIXES)
days = ['月', '火', '水', '木', '金', '土']
json.dumps({'entries': [{'subject_name': name, 'quarter': term, 'day': days.index(day)+1, 'period': int(period)} for name, term, day, period in courses], 'skipped': dict(skipped)}, ensure_ascii=False)
`);
    postMessage({ type: 'done', ...JSON.parse(serialized) });
  } catch (error) {
    postMessage({ type: 'error', message: String(error.message || error) });
  }
};
