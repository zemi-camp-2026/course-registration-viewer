const runtime = 'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/';
const status = message => postMessage({ type: 'status', message });

self.onmessage = async ({ data }) => {
    try {
        const started = performance.now();
        status('Python環境を準備中…');
        importScripts(runtime + 'pyodide.js');
        const pyodide = await loadPyodide({ indexURL: runtime });
        await pyodide.loadPackage(['micropip', 'cryptography', 'charset-normalizer', 'pillow']);
        status('PDF解析ライブラリを準備中…');
        await pyodide.runPythonAsync(`
import micropip
await micropip.install(['pdfminer.six==20251107', 'pdfplumber==0.11.8'], deps=False)
`);
        const response = await fetch('pdf_to_courses_csv.py');
        if (!response.ok) throw new Error('解析スクリプトを取得できません');
        pyodide.FS.writeFile('/tmp/pdf_to_courses_csv.py', await response.text());
        pyodide.FS.writeFile('/tmp/input.pdf', new Uint8Array(data.bytes));
        pyodide.globals.set('comparison', data.comparison);
        const ready = performance.now();
        status('PDFを解析中…（時間がかかる場合があります）');
        const serialized = await pyodide.runPythonAsync(`
import sys, io, csv, json
from collections import Counter
sys.path.insert(0, '/tmp')
import pdf_to_courses_csv as parser
entries = parser.fill_blank_terms(parser.extract_entries('/tmp/input.pdf'))
courses, skipped = parser.build_course_list(entries, parser.TARGET_DEPTS, parser.EXCLUDE_PREFIXES)
if not courses:
    raise ValueError('授業データが見つかりません')
buffer = io.StringIO(newline='')
writer = csv.writer(buffer)
header = ['授業名', '学期', '曜日', '限']
writer.writerow(header)
writer.writerows(courses)
report = {'読み取った行数': len(entries), '出力件数': len(courses), '除外理由': dict(skipped)}
if comparison is not None:
    reader = csv.reader(io.StringIO(comparison.lstrip('\\ufeff')))
    if next(reader, None) != header:
        raise ValueError('比較用CSVのヘッダーが一致しません')
    expected_rows = Counter(tuple(row) for row in reader)
    actual_rows = Counter(tuple(map(str, row)) for row in courses)
    report['比較'] = {'一致': expected_rows == actual_rows,
                   '期待件数': sum(expected_rows.values()),
                   '不足': list((expected_rows - actual_rows).elements())[:20],
                   '追加': list((actual_rows - expected_rows).elements())[:20]}
json.dumps({'csv': buffer.getvalue(), 'report': report}, ensure_ascii=False)
`);
        const output = JSON.parse(serialized);
        output.report['準備時間（秒）'] = (ready - started) / 1000;
        output.report['解析・比較時間（秒）'] = (performance.now() - ready) / 1000;
        postMessage({ type: 'done', ...output });
    } catch (error) {
        postMessage({ type: 'error', message: String(error.stack || error) });
    }
};
