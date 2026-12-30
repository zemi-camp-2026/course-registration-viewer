const pdf = document.querySelector('#pdf');
const expected = document.querySelector('#expected');
const run = document.querySelector('#run');
const cancel = document.querySelector('#cancel');
const download = document.querySelector('#download');
const status = document.querySelector('#status');
const result = document.querySelector('#result');
let worker;
let output;

function finish(message) {
    worker?.terminate();
    worker = undefined;
    run.disabled = false;
    cancel.disabled = true;
    status.textContent = message;
}

run.onclick = async () => {
    const file = pdf.files[0];
    if (!file || file.size >= 20 * 1024 * 1024) {
        status.textContent = '20MB未満のPDFを選択してください。';
        return;
    }
    run.disabled = true;
    download.disabled = true;
    result.textContent = '';
    status.textContent = 'ファイルを読み込み中…';
    try {
        const bytes = await file.arrayBuffer();
        const comparison = expected.files[0] ? await expected.files[0].text() : null;
        worker = new Worker('worker.js');
        cancel.disabled = false;
        worker.onmessage = ({ data }) => {
            if (data.type === 'status') status.textContent = data.message;
            if (data.type === 'error') {
                result.textContent = data.message;
                finish('解析失敗');
            }
            if (data.type === 'done') {
                output = data.csv;
                result.textContent = JSON.stringify(data.report, null, 2) + '\n\n' + output.slice(0, 3000);
                download.disabled = false;
                finish('解析完了');
            }
        };
        worker.onerror = event => finish(`実行エラー: ${event.message}`);
        worker.postMessage({ bytes, comparison }, [bytes]);
    } catch (error) {
        finish(`読み込み失敗: ${error.message}`);
    }
};
cancel.onclick = () => finish('中止しました');
download.onclick = () => {
    const url = URL.createObjectURL(new Blob(['\uFEFF', output], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'courses.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
};
