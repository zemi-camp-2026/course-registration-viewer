import { chromium } from '../../e2e/node_modules/playwright/index.mjs';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const fixture = process.argv[2];
if (!fixture) throw new Error('受領した courses_csv フォルダのパスを指定してください');
const files = { '/': 'index.html', '/app.js': 'app.js', '/worker.js': 'worker.js', '/pdf_to_courses_csv.py': 'pdf_to_courses_csv.py' };
const server = createServer(async (request, response) => {
    const name = files[request.url];
    if (!name) { response.writeHead(404).end(); return; }
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.html') ? 'text/html' : 'text/plain';
    response.writeHead(200, { 'Content-Type': `${type}; charset=utf-8` });
    response.end(await readFile(new URL(name, import.meta.url)));
});
await new Promise(ready => server.listen(0, '127.0.0.1', ready));
let browser;
try {
    browser = await chromium.launch();
    const page = await browser.newPage();
    let colorWarnings = 0;
    page.on('console', message => {
        if (message.text().startsWith('Cannot set gray non-stroke color')) colorWarnings++;
        else console.log(message.type(), message.text());
    });
    page.on('requestfailed', request => console.log('request failed', request.url(), request.failure()));
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.locator('#pdf').setInputFiles(resolve(fixture, 'input/2026schedule.pdf'));
    await page.locator('#expected').setInputFiles(resolve(fixture, 'output/2026schedule.csv'));
    await page.locator('#run').click();
    await page.waitForFunction(() => /解析完了|解析失敗|エラー|読み込み失敗/.test(document.querySelector('#status').textContent), { }, { timeout: 600000 });
    const status = await page.locator('#status').innerText();
    const result = await page.locator('#result').innerText();
    console.log(status, result.split('\n\n')[0], `PDF色指定の警告: ${colorWarnings}件`);
    if (status !== '解析完了' || !result.includes('"一致": true')) throw new Error('CSV比較に失敗しました');
} finally {
    await browser?.close();
    server.close();
}
