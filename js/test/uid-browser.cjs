// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0
// Run with Playwright and Chromium installed: node js/test/uid-browser.cjs
const {chromium} = require('playwright');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');

test('offline getUuid in a browser and a module Worker', {timeout: 30000}, async t => {
    const browser = await chromium.launch();
    t.after(() => browser.close());
    const context = await browser.newContext({offline: true});
    // Serve only the local ES modules from memory, without an HTTP server.
    const origin = 'https://toolbox.test';
    const run = `
        import {getUuid} from '/src/index.js';
        import {checkGenerator, checkVectors} from '/test/uid-checks.js';
        checkVectors();
        checkGenerator(getUuid);
    `;
    await context.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin) return route.abort();
        if (url.pathname === '/') return route.fulfill({contentType: 'text/html', body: '<!doctype html>'});
        if (url.pathname === '/window.js') return route.fulfill({contentType: 'text/javascript', body: run});
        if (url.pathname === '/worker.js') {
            return route.fulfill({contentType: 'text/javascript', body: run + 'postMessage("ok");'});
        }
        if (!/^\/(src\/([\w-]+\/)*[\w-]+|test\/uid-checks)\.js$/.test(url.pathname)) return route.abort();
        return route.fulfill({contentType: 'text/javascript', body: readFileSync(join(__dirname, '..', url.pathname))});
    });
    const page = await context.newPage();
    await page.goto(origin);
    await page.evaluate(async () => {
        await import('/window.js');
        await new Promise((resolve, reject) => {
            const worker = new Worker('/worker.js', {type: 'module'});
            worker.onerror = event => reject(new Error(event.message));
            worker.onmessage = event => event.data === 'ok' ? resolve() : reject(new Error(event.data));
        });
    });
});
