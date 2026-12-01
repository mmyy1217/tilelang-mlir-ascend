import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { checkTracingTool } from '../../assets/skills/harness-tracer-show/assets/pi-tracing-check.mjs';

test('pi checks attributable SSH launches and permits routine report edits', t => {
  const cwd = mkdtempSync(join(tmpdir(), 'pi-tracing-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  function cli(script, args) {
    const result = spawnSync('python3', ['assets/skills/' + script, '--workspace', cwd,
      '--project', 'fixture', '--owner', 'test', ...args], { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
  }
  cli('harness-new-project/scripts/projectctl.py', ['create', '--title', 'fixture']);
  cli('harness-resume/scripts/searchctl.py', ['init', '--operator', 'fixture', '--task-contract', 'contract',
    '--hypothesis', 'fixture', '--scope', 'test']);
  cli('harness-new-project/scripts/projectctl.py', ['tracing', 'enable', '--command', 'python3']);
  const run = join(cwd, '.workspace/fixture/runs/first');
  mkdirSync(run, {recursive:true});
  writeFileSync(join(run, 'RESULT.md'), 'done');
  const call = (toolName, input) => checkTracingTool({toolName, input}, {cwd});
  assert.equal(call('read', {path: 'DELIVERY.md'}), undefined);
  assert.equal(call('bash', {command: 'cat docs/DELIVERY.md'}), undefined);
  assert.equal(call('bash', {command: 'ssh board uptime'}), undefined);
  assert.equal(call('bash', {command: 'ssh board "grep nohup job.log"'}), undefined);
  assert.equal(call('write', {path: 'docs/DELIVERY.md', content: 'done'}), undefined);
  assert.equal(call('edit', {path: '.workspace/fixture/DELIVERY.md'}), undefined);
  assert.match(call('bash', {command: 'ssh board bash bench.sh'}).reason, /matching request in intent state/);
  mkdirSync(join(cwd, '.workspace/broken'));
  writeFileSync(join(cwd, '.workspace/broken/project.json'), '{');
  assert.equal(call('bash', {command: 'ssh board bash bench.sh'}), undefined);
  assert.match(call('bash', {command: 'HARNESS_PROJECT=fixture ssh board bash bench.sh'}).reason, /matching request/);
  assert.match(call('bash', {command: 'HARNESS_PROJECT=broken ssh board bash bench.sh'}).reason, /broken.*project.json/);
  writeFileSync(join(cwd, '.workspace/broken/project.json'), JSON.stringify({status:'active', tracing:{enabled:false}}));
  assert.equal(call('bash', {command: 'HARNESS_PROJECT=broken ssh board bash bench.sh'}), undefined);
});
