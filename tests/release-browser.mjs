// Explicit browser acceptance test; existing cached Playwright or an installed copy.
// PLAYWRIGHT_MODULE points to the Playwright package's index.mjs, not project data.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const server = spawn('backend/.venv/bin/python', ['-m','release_lab.demo'], {stdio:['pipe','pipe','inherit']});
const lines = createInterface({input:server.stdout})[Symbol.asyncIterator]();
async function next() { const line=await lines.next();assert.ok(!line.done,'lab exited');return JSON.parse(line.value); }
async function command(action, release) {server.stdin.write(JSON.stringify({action,release})+'\n');return next();}
let browser;
try {
  const lab=await next();
  browser=await chromium.launch({headless:true, ...(process.env.PLAYWRIGHT_CHANNEL ? {channel:process.env.PLAYWRIGHT_CHANNEL} : {})});
  const context=await browser.newContext();
  // External fonts are irrelevant to release consistency; make no external calls.
  await context.route('**/*', route => route.request().url().startsWith(lab.url) ? route.continue() : route.abort());
  const old=await context.newPage();
  await old.goto(lab.url+'/#dashboard');
  await old.getByText('6 valid intervals in the active filters; exact median, displayed to 1 decimal.',{exact:true}).waitFor();
  assert.match(old.url(),/releases\/a\//);
  await command('activate','b');
  const fresh=await context.newPage();await fresh.goto(lab.url+'/#dashboard');
  await fresh.getByText('7 valid intervals in the active filters; exact median, displayed to 1 decimal.',{exact:true}).waitFor();
  assert.match(fresh.url(),/releases\/b\//);
  // Load the assistant lazy chunk in the OLD tab only after activation.
  await old.getByRole('link',{name:'Data assistant',exact:true}).click();
  await old.getByRole('button',{name:'How many records have no closure date?',exact:true}).click();
  await old.getByText('Missing closure dates: 1',{exact:true}).waitFor();
  await fresh.getByRole('link',{name:'Data assistant',exact:true}).click();
  await fresh.getByRole('button',{name:'How many records have no closure date?',exact:true}).click();
  await fresh.getByText('Missing closure dates: 0',{exact:true}).waitFor();
  const mismatch=await old.evaluate(async sid => (await fetch('/releases/a/api/assistant',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:'Count records',snapshotId:sid})})).status,lab.refs.b.snapshotId);
  assert.equal(mismatch,409);
  await command('stop','a');
  assert.equal(await old.evaluate(async()=> (await fetch('/releases/a/api/health')).status),503);
  await command('restart','a');
  assert.equal(await old.evaluate(async()=> (await (await fetch('/releases/a/api/health')).json()).snapshotId),lab.refs.a.snapshotId);
  await command('rollback');
  const rollback=await context.newPage();await rollback.goto(lab.url+'/#dashboard');
  await rollback.getByText('6 valid intervals in the active filters; exact median, displayed to 1 decimal.',{exact:true}).waitFor();
  assert.equal(await fresh.evaluate(async()=> (await (await fetch('/releases/b/api/health')).json()).snapshotId),lab.refs.b.snapshotId);
  await old.reload();await old.getByRole('button',{name:'How many records have no closure date?',exact:true}).waitFor();
  console.log('PASS: real Chromium old/new tabs, lazy chunks, exact sample counts, assistant evidence values, stale mismatch, worker restart, rollback and pinned reload');
} finally {
  if(browser) await browser.close();
  if(server.exitCode===null){server.stdin.write('{"action":"exit"}\n');server.stdin.end();await new Promise(resolve=>server.once('exit',resolve));}
}
