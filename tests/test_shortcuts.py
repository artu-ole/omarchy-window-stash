"""Shortcut persistence/conflicts and isolated Lua handle ownership."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'controller'))
import shortcuts


class FakeIPC:
    def __init__(self, binds=(), owned=()):
        self.binds = list(binds)
        self.owned = list(owned)
        self.calls = []
        self.apply_error = None
        self.on_apply = None

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == 'repl':
            return json.dumps(self.owned)
        if args[0] == 'binds':
            return json.dumps(self.binds)
        if self.on_apply:
            self.on_apply()
        return self.apply_error or 'ok'


class ReloadIPC(FakeIPC):
    """Replace the Lua registry between the runtime read and apply requests."""
    def __init__(self, resets=1, replacement=None, on_reset=None):
        super().__init__()
        self.owner = 'current-generation'
        self.resets = resets
        self.replacement = replacement
        self.on_reset = on_reset
        self.attempts = 0
        self.reclaims = 0

    def __call__(self, *args):
        if args[0] == 'repl' and 'local vacant=' in args[1]:
            self.calls.append(args)
            self.reclaims += 1
            vacant = self.owner is None
            if vacant:
                self.owner = 'current-generation'
            return 'true' if vacant else 'false'
        if args[0] == 'eval' and 'm.apply(' in args[1]:
            self.calls.append(args)
            self.attempts += 1
            if self.resets:
                self.resets -= 1
                self.owner = self.replacement
                if self.on_reset:
                    self.on_reset(self)
            return 'ok' if self.owner == 'current-generation' else 'error: '+shortcuts.OWNER_CHANGED
        return super().__call__(*args)


def binding(key='D', mods=64, description='Other action', arg='17', **extra):
    result = dict(key=key, modmask=mods, dispatcher='__lua', arg=arg, description=description, submap='')
    result.update(extra)
    return result


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.config = Path(self.directory.name)/'shell.json'
        self.original = {'bar': {'position': 'top'}, 'plugins': [
            {'id': 'other.plugin', 'secretPlaceholder': 'unchanged'},
            {'id': shortcuts.PLUGIN, 'presentation': 'floating', 'previewDelay': 321}]}
        self.config.write_text(json.dumps(self.original))

    def test_normalization_supports_common_keys_aliases_and_disabled(self):
        for text, expected in [('shift + meta + control + a', 'SUPER + CTRL + SHIFT + A'),
                               ('alt+f24', 'ALT + F24'), ('win + Enter', 'SUPER + Return'),
                               ('ctrl+PgDn', 'CTRL + Page_Down'), ('SUPER + /', 'SUPER + slash'),
                               ('SHIFT + plus', 'SHIFT + plus'), ('KP_1', 'KP_1'),
                               ('XF86AudioMute', 'XF86AudioMute'), ('  ', '')]:
            self.assertEqual(shortcuts.normalize(text), expected)
        for text in (None, True, 5, 'SUPER', 'CTRL+CTRL+A', 'SUPER+A+B', 'SUPER++A', 'ALT+F25',
                     'mouse:272', 'code:38', 'SUPER + not-a-key', 'SUPER + A\n',
                     'SUPER + A"; error("x")', 'SUPER + é', 'SUPER + '+('A'*97)):
            with self.subTest(text=text), self.assertRaises(ValueError):
                shortcuts.normalize(text)

    def test_legacy_defaults_and_explicit_disabled_are_preserved(self):
        self.assertEqual(shortcuts.DEFAULT_SHORTCUTS,
                         {'minimizeShortcut': 'SUPER + D', 'restoreLastShortcut': 'SUPER + Z',
                          'restoreOldestShortcut': 'SUPER + ALT + Z', 'searchShortcut': 'SUPER + SHIFT + Z'})
        self.assertEqual(shortcuts.settings({}), shortcuts.DEFAULT_SHORTCUTS)
        self.assertEqual(shortcuts.settings({'minimizeShortcut': '', 'restoreLastShortcut': 'ctrl+z',
                                             'restoreOldestShortcut': False}),
                         {'minimizeShortcut': '', 'restoreLastShortcut': 'CTRL + Z',
                          'restoreOldestShortcut': shortcuts.DEFAULT_SHORTCUTS['restoreOldestShortcut'],
                          'searchShortcut': 'SUPER + SHIFT + Z'})
        disabled = dict.fromkeys(shortcuts.DEFAULT_SHORTCUTS, '')
        self.assertEqual(shortcuts.settings(disabled), disabled)
        previous = {'minimizeShortcut': 'SUPER + ALT + A', 'restoreLastShortcut': 'SUPER + ALT + Z',
                    'restoreOldestShortcut': ''}
        self.assertEqual(shortcuts.settings(previous), dict(previous, searchShortcut='SUPER + SHIFT + Z'))
        self.assertEqual(shortcuts.settings({'minimizeShortcut': None})['minimizeShortcut'], shortcuts.DEFAULT_SHORTCUTS['minimizeShortcut'])
        self.assertEqual(shortcuts.settings({'minimizeShortcut': 'SUPER + A', 'restoreLastShortcut': 'SUPER + Z'}),
                         dict(shortcuts.DEFAULT_SHORTCUTS,minimizeShortcut='SUPER + A',restoreLastShortcut='SUPER + Z'))

    def test_duplicate_or_foreign_conflicts_do_not_change_settings_or_apply(self):
        before = self.config.read_bytes()
        cases = [('restoreOldestShortcut', shortcuts.DEFAULT_SHORTCUTS['restoreLastShortcut'], FakeIPC()),
                 ('restoreOldestShortcut', 'ALT+F2', FakeIPC([binding('F2', 8)])),
                 ('minimizeShortcut', 'SUPER+A', FakeIPC([binding('A',mods=64,description='Window Stash: pretend')]))]
        for key, value, ipc in cases:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'already'):
                shortcuts.configure(self.config, key, value, ipc)
            self.assertEqual(self.config.read_bytes(), before)
            self.assertFalse(any(args[0] == 'eval' for args in ipc.calls))

    def test_ownership_requires_exact_handles_and_consumes_only_one_duplicate(self):
        owned = binding(description='Window Stash: minimize focused window')
        self.assertEqual(shortcuts.validate(shortcuts.DEFAULT_SHORTCUTS, [owned], [owned]), shortcuts.DEFAULT_SHORTCUTS)
        for changed in ({'arg': '18'}, {'description': 'Changed'}, {'dispatcher': 'exec'}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                shortcuts.validate(shortcuts.DEFAULT_SHORTCUTS, [dict(owned, **changed)], [owned])
        with self.assertRaises(ValueError):
            shortcuts.validate(shortcuts.DEFAULT_SHORTCUTS, [owned, copy.deepcopy(owned)], [owned])

    def test_context_specific_and_explicit_disabled_foreign_bindings(self):
        values = shortcuts.DEFAULT_SHORTCUTS
        for foreign in (binding(enabled=False), binding(disabled=True), binding(submap='resize')):
            self.assertEqual(shortcuts.validate(values, [foreign]), values)
        with self.assertRaises(ValueError):
            shortcuts.validate(values, [binding(submap='resize', submap_universal='true')])

    def test_success_merges_only_target_setting_and_returns_canonical_value(self):
        ipc = FakeIPC()
        result = shortcuts.configure(self.config, 'restoreOldestShortcut', 'alt + shift + f2', ipc)
        expected = copy.deepcopy(self.original)
        expected['plugins'][1]['restoreOldestShortcut'] = 'ALT + SHIFT + F2'
        self.assertEqual(json.loads(self.config.read_text()), expected)
        self.assertEqual(result['key'], 'restoreOldestShortcut')
        self.assertEqual(result['binding'], 'ALT + SHIFT + F2')
        self.assertTrue(result['ok'])
        self.assertEqual([args[0] for args in ipc.calls], ['repl', 'binds', 'eval'])
        self.assertIn("('runtime')", ipc.calls[-1][1])

    def test_conflicts_recheck_under_the_shared_lock_and_serialize_bootstrap(self):
        ipc = FakeIPC()
        with patch.object(shortcuts, '_locked', wraps=shortcuts._locked) as lock:
            shortcuts.configure(self.config, 'restoreOldestShortcut', 'ALT+F2', ipc)
            shortcuts.sync(self.config, ipc)
            shortcuts.disable(self.config, ipc)
        self.assertEqual(lock.call_count, 3)
        self.assertTrue((self.config.parent/'.window-stash-shortcuts.lock').exists())
        self.assertIn('m.disable()', ipc.calls[-1][1])

    def test_delayed_sync_disables_owned_handles_when_plugin_is_denied(self):
        self.original['disabledPlugins']=['other.disabled',shortcuts.PLUGIN]
        self.config.write_text(json.dumps(self.original))
        before=self.config.read_bytes()
        ipc=FakeIPC([binding()])
        with patch.object(shortcuts,'_locked',wraps=shortcuts._locked) as lock:
            result=shortcuts.sync(self.config,ipc)
        lock.assert_called_once_with(self.config.resolve())
        self.assertEqual(result,{'ok':True,'action':'shortcuts-disabled'})
        self.assertEqual(len(ipc.calls),1)
        self.assertEqual(ipc.calls[0][0],'eval')
        self.assertIn('m.disable()',ipc.calls[0][1])
        self.assertNotIn('m.apply(',ipc.calls[0][1])
        self.assertEqual(self.config.read_bytes(),before)

    def test_denied_plugin_disable_failure_is_reported_without_applying(self):
        self.original['disabledPlugins']=[shortcuts.PLUGIN]
        self.config.write_text(json.dumps(self.original))
        ipc=FakeIPC()
        ipc.apply_error='error: handle disable failed'
        with self.assertRaisesRegex(RuntimeError,'handle disable failed'):
            shortcuts.sync(self.config,ipc)
        self.assertEqual(len(ipc.calls),1)
        self.assertNotIn('m.apply(',ipc.calls[0][1])

    def test_another_disabled_plugin_does_not_prevent_sync(self):
        self.original['disabledPlugins']=['other.disabled']
        self.config.write_text(json.dumps(self.original))
        ipc=FakeIPC()
        result=shortcuts.sync(self.config,ipc)
        self.assertEqual(result['shortcuts'],shortcuts.DEFAULT_SHORTCUTS)
        self.assertEqual([arguments[0] for arguments in ipc.calls],['repl','binds','eval'])
        self.assertIn('m.apply(',ipc.calls[-1][1])

    def test_default_dispatch_selects_shell_and_explicit_argv_is_preserved(self):
        expected=[sys.executable,str(ROOT/'controller/stash.py')]
        self.assertEqual(shortcuts.controller_command(),expected)
        self.assertEqual(shortcuts.controller_command(Path('/tmp/legacy wrapper')),['/tmp/legacy wrapper'])
        explicit=['/tmp/python executable',"/tmp/user's plugin/controller.py"]
        self.assertEqual(shortcuts.controller_command(explicit),explicit)
        for invalid in ([],[''],[None],False,''):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):shortcuts.controller_command(invalid)
        ipc=FakeIPC()
        shortcuts.sync(self.config,ipc)
        self.assertIn(shortcuts.lua_source(shortcuts.DEFAULT_SHORTCUTS)+',nil)',ipc.calls[-1][1])
        self.assertNotIn('stash.py',ipc.calls[-1][1])
        shortcuts.sync(self.config,ipc,binary=explicit)
        for argument in explicit:
            self.assertIn(shortcuts._lua(argument),ipc.calls[-1][1])
        self.assertNotIn('.local/bin/window-stash',ipc.calls[-1][1])

    def test_startup_conflict_keeps_other_actions_and_desired_preferences(self):
        before=self.config.read_bytes()
        ipc=FakeIPC([binding(description='Existing desktop action')])
        result=shortcuts.sync(self.config,ipc)
        self.assertTrue(result['ok'])
        self.assertEqual(result['shortcuts'],shortcuts.DEFAULT_SHORTCUTS)
        self.assertEqual(result['activeShortcuts'],dict(shortcuts.DEFAULT_SHORTCUTS,minimizeShortcut=''))
        self.assertEqual(set(result['conflicts']),{'minimizeShortcut'})
        self.assertIn('Existing desktop action',result['conflicts']['minimizeShortcut'])
        self.assertIn('Settings',result['conflicts']['minimizeShortcut'])
        self.assertIn('minimizeShortcut=""',ipc.calls[-1][1])
        self.assertIn('restoreLastShortcut="SUPER + Z"',ipc.calls[-1][1])
        self.assertIn('restoreOldestShortcut="SUPER + ALT + Z"',ipc.calls[-1][1])
        self.assertEqual(self.config.read_bytes(),before)

    def test_startup_duplicate_only_disables_the_later_action_without_changing_preferences(self):
        self.original['plugins'][1].update(minimizeShortcut='ALT + F8',restoreLastShortcut='ALT + F8')
        self.config.write_text(json.dumps(self.original))
        before=self.config.read_bytes()
        result=shortcuts.sync(self.config,FakeIPC())
        self.assertEqual(result['activeShortcuts']['minimizeShortcut'],'ALT + F8')
        self.assertEqual(result['activeShortcuts']['restoreLastShortcut'],'')
        self.assertEqual(set(result['conflicts']),{'restoreLastShortcut'})
        self.assertEqual(self.config.read_bytes(),before)

    def test_owner_claim_is_locked_and_sync_checks_the_current_owner(self):
        ipc=FakeIPC()
        with patch.object(shortcuts,'_locked',wraps=shortcuts._locked) as lock:
            result=shortcuts.claim('current-generation',self.config,ipc)
        lock.assert_called_once_with(self.config.resolve())
        self.assertEqual(result['owner'],'current-generation')
        self.assertIn('m.claim("current-generation")',ipc.calls[-1][1])
        shortcuts.sync(self.config,ipc,owner='current-generation')
        self.assertIn(',"current-generation")',ipc.calls[-1][1])
        self.assertIn('Shortcut owner changed',ipc.calls[-1][1])

    def test_sync_recovers_a_config_reload_between_runtime_read_and_apply(self):
        ipc = ReloadIPC()
        before = self.config.read_bytes()
        result = shortcuts.sync(self.config, ipc, owner='current-generation')
        self.assertEqual(result['activeShortcuts'], shortcuts.DEFAULT_SHORTCUTS)
        self.assertEqual((ipc.attempts, ipc.reclaims, ipc.owner), (2, 1, 'current-generation'))
        self.assertEqual(sum('m.inspect()' in call[1] for call in ipc.calls), 2)
        self.assertEqual(self.config.read_bytes(), before)

    def test_sync_never_reclaims_a_successor_owner(self):
        ipc = ReloadIPC(replacement='successor-generation')
        with self.assertRaisesRegex(RuntimeError, shortcuts.OWNER_CHANGED):
            shortcuts.sync(self.config, ipc, owner='current-generation')
        self.assertEqual((ipc.attempts, ipc.reclaims, ipc.owner), (1, 1, 'successor-generation'))
        self.assertFalse(any('m.claim(' in call[1] and 'if vacant' not in call[1] for call in ipc.calls))

    def test_sync_bounds_repeated_reload_attempts(self):
        ipc = ReloadIPC(resets=10)
        before = self.config.read_bytes()
        with self.assertRaisesRegex(RuntimeError, shortcuts.OWNER_CHANGED):
            shortcuts.sync(self.config, ipc, owner='current-generation')
        self.assertEqual((ipc.attempts, ipc.reclaims), (3, 2))
        self.assertEqual(self.config.read_bytes(), before)

    def test_sync_retry_rereads_settings_and_new_conflicts(self):
        def changed(ipc):
            self.original['plugins'][1]['minimizeShortcut'] = 'ALT + F8'
            self.config.write_text(json.dumps(self.original))
            ipc.binds = [binding('F8', mods=8, description='Reloaded desktop action')]
        ipc = ReloadIPC(on_reset=changed)
        result = shortcuts.sync(self.config, ipc, owner='current-generation')
        self.assertEqual(result['shortcuts']['minimizeShortcut'], 'ALT + F8')
        self.assertEqual(result['activeShortcuts']['minimizeShortcut'], '')
        self.assertIn('Reloaded desktop action', result['conflicts']['minimizeShortcut'])
        self.assertEqual(json.loads(self.config.read_text()), self.original)

    def test_sync_retry_respects_plugin_disable_during_reload(self):
        def disabled(ipc):
            self.original['disabledPlugins'] = [shortcuts.PLUGIN]
            self.config.write_text(json.dumps(self.original))
        ipc = ReloadIPC(on_reset=disabled)
        self.assertEqual(shortcuts.sync(self.config, ipc, owner='current-generation')['action'], 'shortcuts-disabled')
        self.assertEqual(ipc.attempts, 1)
        self.assertIn('m.disable()', ipc.calls[-1][1])
        self.assertEqual(json.loads(self.config.read_text()), self.original)

    def test_sync_does_not_retry_unrelated_apply_failures(self):
        ipc = FakeIPC()
        ipc.apply_error = 'error: could not create binding'
        with self.assertRaisesRegex(RuntimeError, 'could not create binding'):
            shortcuts.sync(self.config, ipc, owner='current-generation')
        self.assertEqual([call[0] for call in ipc.calls], ['repl', 'binds', 'eval'])

    @unittest.skipUnless(shutil.which('lua'), 'Standalone Lua interpreter unavailable')
    def test_reload_reclaim_lua_claims_only_an_absent_owner_atomically(self):
        calls = []
        self.assertTrue(shortcuts._reclaim_after_reload('current-generation',
                                                      lambda *args: calls.append(args) or 'true'))
        script = Path(self.directory.name)/'reclaim.lua'
        script.write_text('''
local reclaim=assert(load(arg[1]))
assert(reclaim()==true and _community_window_stash_shortcuts.owner=='current-generation')
assert(reclaim()==false and _community_window_stash_shortcuts.owner=='current-generation')
_community_window_stash_shortcuts.owner='successor-generation'
assert(reclaim()==false and _community_window_stash_shortcuts.owner=='successor-generation')
_community_window_stash_shortcuts.version=1
assert(reclaim()==false and _community_window_stash_shortcuts.owner=='successor-generation')
assert(_community_window_stash_shortcuts.version==1)
''')
        result = subprocess.run(['lua', str(script), calls[0][1]], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cleanup_and_owner_query_do_not_load_files_from_a_removed_checkout(self):
        ipc=FakeIPC()
        with patch.object(shortcuts,'__file__','/deleted plugin/controller/shortcuts.py'):
            shortcuts.disable(self.config,ipc,owner='old-generation')
            for answer,expected in (('true',True),('false',False)):
                calls=[]
                def query(*args):calls.append(args);return answer
                self.assertIs(shortcuts.is_owner('old-generation',query),expected)
                self.assertNotIn('loadfile',calls[0][1])
            self.assertNotIn('loadfile',ipc.calls[-1][1])
            self.assertIn('m.owner=="old-generation"',ipc.calls[-1][1])
        with self.assertRaisesRegex(RuntimeError,'ownership'):
            shortcuts.is_owner('old-generation',lambda *_:'[]')
        for invalid in ('',None,'x\n',[1],'x'*129):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                shortcuts.is_owner(invalid,lambda *_:self.fail('Invalid token reached IPC'))

    def test_apply_failure_never_persists_new_value(self):
        before = self.config.read_bytes()
        ipc = FakeIPC()
        ipc.apply_error = 'error: failed to create binding'
        with self.assertRaisesRegex(RuntimeError, 'failed to create'):
            shortcuts.configure(self.config, 'restoreOldestShortcut', 'ALT+F2', ipc)
        self.assertEqual(self.config.read_bytes(), before)

    def test_persist_failure_restores_previous_runtime_shortcuts(self):
        ipc = FakeIPC()
        before = self.config.read_bytes()
        with patch.object(shortcuts, '_atomic_json', side_effect=OSError('disk unavailable')):
            with self.assertRaises(OSError):
                shortcuts.configure(self.config, 'restoreOldestShortcut', 'ALT+F2', ipc)
        self.assertEqual(self.config.read_bytes(), before)
        applies = [args[1] for args in ipc.calls if args[0] == 'eval']
        self.assertEqual(len(applies), 2)
        self.assertIn('restoreOldestShortcut="ALT + F2"', applies[0])
        self.assertIn('restoreOldestShortcut="SUPER + ALT + Z"', applies[1])

    def test_unrelated_setting_edit_during_ipc_is_merged(self):
        ipc = FakeIPC()
        def unrelated_edit():
            data = json.loads(self.config.read_text())
            data['plugins'][0]['otherSetting'] = 7
            data['plugins'][1]['iconOpacity'] = 72
            self.config.write_text(json.dumps(data))
        ipc.on_apply = unrelated_edit
        shortcuts.configure(self.config, 'restoreOldestShortcut', 'ALT+F2', ipc)
        result = json.loads(self.config.read_text())
        self.assertEqual(result['plugins'][0]['otherSetting'], 7)
        self.assertEqual(result['plugins'][1]['iconOpacity'], 72)
        self.assertEqual(result['plugins'][1]['restoreOldestShortcut'], 'ALT + F2')

    def test_read_only_export_never_uses_ipc_or_changes_files(self):
        before = self.config.read_bytes()
        result = subprocess.run([sys.executable, str(ROOT/'controller/shortcuts.py'), 'export', str(self.config)],
                                text=True, capture_output=True, env=dict(os.environ, PATH='', PYTHONDONTWRITEBYTECODE='1'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith('return {'))
        self.assertIn('restoreOldestShortcut="SUPER + ALT + Z"', result.stdout)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual([p.name for p in self.config.parent.iterdir()], ['shell.json'])

    @unittest.skipUnless(shutil.which('lua'), 'Standalone Lua interpreter unavailable')
    def test_exact_lua_handles_reuse_disable_failure_and_async_bootstrap(self):
        script = r'''
local all, timers, executions = {}, {}, {}
local fail
hl = { dsp = { exec_cmd = function(command) return command end } }
function hl.bind(chord, dispatcher, options)
  if chord == fail then error('mock registration failed') end
  local handle = { key = chord:match('([^+]+)$'):match('^%s*(.-)%s*$'), modmask = 64,
    description = options.description, handler = '__lua', arg = tostring(#all + 1), submap = '', enabled = true }
  function handle:set_enabled(value) self.enabled = value end
  function handle:is_enabled() if self.expired then return nil end; return self.enabled end
  all[#all + 1] = handle
  return handle
end
function hl.timer(callback, options) timers[#timers + 1] = { callback, options }; return {} end
function hl.exec_cmd(command) executions[#executions + 1] = command end
local foreign = hl.bind('SUPER + A', 'foreign', {description='Foreign binding'})
local module = assert(loadfile(arg[1]))('runtime')
assert(#timers == 0)
local defaults = {minimizeShortcut='SUPER + A',restoreLastShortcut='SUPER + Z',restoreOldestShortcut=''}
module.apply(defaults, "/tmp/it's stash")
assert(#all == 3 and foreign.enabled)
assert(all[2].enabled and all[3].enabled)
local last = all[3]
module.apply({minimizeShortcut='CTRL + X',restoreLastShortcut='SUPER + Z',restoreOldestShortcut='ALT + F2'}, '/tmp/stash')
assert(not all[2].enabled and foreign.enabled)
assert(#all == 6) -- Binary changes deliberately create independent dispatchers.
local count = #all
module.apply({minimizeShortcut='',restoreLastShortcut='SUPER + Z',restoreOldestShortcut=''}, '/tmp/stash')
module.apply({minimizeShortcut='CTRL + X',restoreLastShortcut='SUPER + Z',restoreOldestShortcut='ALT + F2'}, '/tmp/stash')
assert(#all == count)
local states = {}
for i, h in ipairs(all) do states[i] = h.enabled end
fail = 'CTRL + F9'
local ok = pcall(module.apply, {minimizeShortcut='CTRL + F8',restoreLastShortcut=fail,restoreOldestShortcut=''}, '/tmp/stash')
assert(not ok and #all == count + 1 and not all[#all].enabled)
for i=1,count do assert(all[i].enabled == states[i]) end
module.disable()
assert(foreign.enabled)
for i=2,#all do assert(not all[i].enabled) end
print(module.inspect())
assert(loadfile(arg[1]))()
assert(#timers == 1 and timers[1][2].timeout == 50 and timers[1][2].type == 'oneshot')
assert(#executions == 0)
timers[1][1]()
assert(#executions == 1 and executions[1]:find('python3 ',1,true) == 1)
assert(executions[1]:find(' sync ',1,true))
'''
        path = Path(self.directory.name)/'test.lua'
        path.write_text(script)
        result = subprocess.run(['lua', str(path), str(ROOT/'controller/shortcuts.lua')], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        owned = json.loads(result.stdout)
        self.assertEqual(len(owned), 6)
        self.assertTrue(all(not entry['enabled'] for entry in owned))
        self.assertTrue(all(entry['description'].startswith('Window Stash:') for entry in owned))

    @unittest.skipUnless(shutil.which('lua'), 'Standalone Lua interpreter unavailable')
    def test_argv_quoting_owner_handoff_and_cleanup_after_module_deletion(self):
        root=Path(self.directory.name)
        module=root/'copied shortcuts.lua'
        shutil.copy2(ROOT/'controller/shortcuts.lua',module)
        recorder=root/"controller user's file.py"
        recorder.write_text('import json,sys\nprint(json.dumps(sys.argv[1:]))\n')
        marker=root/'must-not-exist'
        payload="$(touch "+str(marker)+") `touch "+str(marker)+"` user's literal"
        final_argument='two lines\nstay one argument'
        commands=root/'dispatch.txt'
        ipc=FakeIPC()
        shortcuts.disable(self.config,ipc,owner='old-owner');old_cleanup=ipc.calls[-1][1]
        shortcuts.disable(self.config,ipc,owner='new-owner');new_cleanup=ipc.calls[-1][1]
        script=root/'handoff.lua'
        script.write_text(r'''
local all, commands = {}, {}
hl={dsp={exec_cmd=function(command) return command end}}
function hl.bind(chord,command,options)
  local h={handler='__lua',arg=tostring(#all+1),description=options.description,
    key='A',modmask=72,submap='',enabled=true}
  function h:set_enabled(value) self.enabled=value end
  function h:is_enabled() return self.enabled end
  all[#all+1]=h; commands[#commands+1]=command
  return h
end
local foreign=hl.bind('SUPER + A','foreign',{description='Other app'})
local historical=hl.bind('SUPER + A','legacy',{description='Window Stash: old shortcut'})
_community_window_stash_shortcuts={version=1,cache={legacy={handle=historical}}}
local m=assert(loadfile(arg[1]))('runtime')
assert(m.version==4 and not historical.enabled and foreign.enabled)
assert(m.cache.legacy.handle==historical)
local values={minimizeShortcut='SUPER + ALT + A',restoreLastShortcut='',restoreOldestShortcut=''}
local argv={arg[3],arg[4],arg[5],arg[6]}
m.claim('old-owner');assert(m.apply(values,argv,'old-owner'))
assert(#all==3 and all[3].enabled)
local out=assert(io.open(arg[2],'wb'));out:write(commands[3]);out:close()
assert(os.remove(arg[1]));assert(not loadfile(arg[1]))
m.claim('new-owner')
assert(not m.apply(values,argv,'old-owner'))
assert(#all==3 and all[3].enabled)
assert(load(arg[7]))()
assert(all[3].enabled and foreign.enabled)
assert(m.apply(values,argv,'new-owner'))
assert(#all==3)
assert(load(arg[8]))()
assert(not all[3].enabled and foreign.enabled and not historical.enabled)
''')
        result=subprocess.run(['lua',str(script),str(module),str(commands),sys.executable,
                               str(recorder),payload,final_argument,old_cleanup,new_cleanup],
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse(module.exists())
        executed=subprocess.run(commands.read_text(),shell=True,capture_output=True,text=True)
        self.assertEqual(executed.returncode,0,executed.stderr)
        self.assertEqual(json.loads(executed.stdout),[payload,final_argument,'minimize','--shortcut'])
        self.assertFalse(marker.exists(),'A quoted controller argument was executed by the shell')

    @unittest.skipUnless(shutil.which('lua'), 'Standalone Lua interpreter unavailable')
    def test_v3_handles_are_retained_disabled_and_default_binds_call_shell_at_keypress(self):
        script = r'''
local all, commands, point = {}, {}, {x=42,y=10}
hl={dsp={exec_cmd=function(command) return command end}}
function hl.exec_cmd(command) commands[#commands+1]=command end
function hl.get_cursor_pos() return point end
function hl.bind(chord, command, options)
 local handle={enabled=true,command=command,handler='__lua',arg=tostring(#all+1),
   key=chord,modmask=64,description=options.description,submap=''}
 function handle:set_enabled(value) self.enabled=value end
 function handle:is_enabled() return self.enabled end
 all[#all+1]=handle;return handle
end
local foreign=hl.bind('CTRL + F8','foreign',{description='Other app'})
local historical=hl.bind('SUPER + A',"'/tmp/stash' minimize --shortcut",{description='Window Stash: minimize focused window'})
_community_window_stash_shortcuts={version=3,owner='old-generation',cache={old={handle=historical}},
 apply=function() error('STALE_V3_FUNCTION') end}
local m=assert(loadfile(arg[1]))('runtime')
assert(m.version==4 and m.cache.old.handle==historical and not historical.enabled and foreign.enabled)
m.claim('current-generation')
local values={minimizeShortcut='SUPER + A',restoreLastShortcut='SUPER + Z',restoreOldestShortcut='SUPER + ALT + Z'}
assert(m.apply(values,nil,'current-generation'))
assert(#all==5 and #commands==0)
point={x=-1500.25,y=400.5}
all[3].command()
assert(commands[1]=='omarchy-shell window-stash minimizeAt -1500.25 400.5')
for _,bad in ipairs({false,{x='1',y=2},{x=0/0,y=0},{x=0,y=math.huge},{x=-1000001,y=0}}) do
 point=bad;all[3].command()
end
assert(#commands==1)
assert(all[4].command=='omarchy-shell window-stash restoreLast' and all[5].command=='omarchy-shell window-stash restoreOldest')
assert(not historical.enabled and foreign.enabled)
local count=#all
assert(loadfile(arg[1]))('runtime')
assert(m.apply(values,nil,'current-generation') and #all==count)
m.claim('successor')
assert(not m.apply(values,nil,'current-generation'))
assert(all[3].enabled and foreign.enabled)
'''
        result = subprocess.run(['lua', '-', str(ROOT/'controller/shortcuts.lua')], input=script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
