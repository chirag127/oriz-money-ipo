import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

test('built home lists the shell header and ranked section', () => {
  const html = fs.readFileSync(new URL('../dist/index.html', import.meta.url), 'utf8');
  assert.match(html, /data-oriz-header/);
  assert.match(html, /id="picks"/);
});
test('history page built', () => {
  assert.ok(fs.existsSync(new URL('../dist/history/index.html', import.meta.url)));
});
