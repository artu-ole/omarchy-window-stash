const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const root = path.join(__dirname, '..')
const help = vm.createContext({})
vm.runInContext(fs.readFileSync(path.join(root, 'ui/SettingHelp.js'), 'utf8').replace(/^\.pragma library\s*/, ''), help)
const defaults = JSON.parse(execFileSync('python3', ['-B', '-c', 'import json, stash; print(json.dumps(stash.DEFAULTS))'],
  {cwd: path.join(root, 'controller'), encoding: 'utf8'}))

for (const key of Object.keys(defaults)) {
  const body = help.text(key, defaults)
  assert.equal(typeof body, 'string', key)
  assert.ok(body.trim(), 'Missing help for ' + key)
}
assert.equal(help.text('unknown-setting', defaults), '')
assert.doesNotMatch(help.text('floatingPreviewActivation', {floatingPreviewInteraction: 'off'}), /Start interacting/)
assert.match(help.text('floatingPreviewActivation', {floatingPreviewInteraction: 'on'}), /Start interacting/)
assert.match(help.text('sizePreset', {presentation: 'previews'}), /folded/i)
assert.match(help.text('iconOpacity', {presentation: 'previews'}), /preview/i)
console.log('Settings help covers every persisted preference and matches the current mode.')
