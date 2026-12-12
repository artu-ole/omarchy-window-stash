#!/usr/bin/env python3
"""Renew visible preview regions for Wayland drops and optional direct input."""
import contextlib
import json
import os
import re
import select
import signal
import sys
import uuid

sys.dont_write_bytecode = True
from interaction import RESTORE_REASONS, exit_shortcut, interaction_fps, lua_rectangle, monitor_contains, rectangle
from preview import API, PreviewBridge, preview_records
from stash import Stash, lua, workspace_key

MAX_TARGETS = 128
MAX_EXCLUDES = 16
MAX_REQUEST = 262144
RENEW_SECONDS = .5
RELOAD_REQUIRED = 'Reload preview support in Window Stash Settings to use file drag and drop'


def targets_request(value):
    if value is None:
        return []
    if (not isinstance(value, dict) or 'targets' not in value or set(value)-{'targets', 'always', 'raiseAck'}
            or type(value.get('always', False)) is not bool):
        raise ValueError('Use a preview drop-target scene or null')
    ack = value.get('raiseAck', 0)
    if type(ack) is not int or not 0 <= ack <= 9007199254740991:
        raise ValueError('Invalid preview stacking acknowledgement')
    targets = value['targets']
    if not isinstance(targets, list) or len(targets) > MAX_TARGETS:
        raise ValueError('A preview drop scene accepts at most 128 regions')
    result, keys = [], set()
    for item in targets:
        allowed = {'id', 'monitor', 'viewKey', 'bounds', 'rect', 'excludeRects', 'order', 'eligible', 'stackable'}
        if not isinstance(item, dict) or set(item)-allowed:
            raise ValueError('Invalid preview drop target')
        monitor, key = item.get('monitor'), item.get('viewKey')
        for label, text, limit in (('monitor', monitor, 128), ('viewKey', key, 256)):
            if (not isinstance(text, str) or not 0 < len(text) <= limit
                    or any(ord(c) < 32 or ord(c) == 127 for c in text)):
                raise ValueError('Invalid drop-target '+label)
        if (monitor, key) in keys:
            raise ValueError('Duplicate preview drop region')
        keys.add((monitor, key))
        eligible, order = item.get('eligible', True), item.get('order', 0)
        if type(eligible) is not bool or type(order) is not int or not 0 <= order <= 2147483647:
            raise ValueError('Use boolean eligibility and a nonnegative integer stacking order')
        stackable = item.get('stackable', False)
        if type(stackable) is not bool:
            raise ValueError('Use a boolean stacking flag')
        ident = item.get('id')
        if eligible and (not isinstance(ident, str) or not re.fullmatch(r'[0-9a-f]{32}', ident)):
            raise ValueError('An eligible drop target needs an exact stash record ID')
        excluded = item.get('excludeRects', [])
        if not isinstance(excluded, list) or len(excluded) > MAX_EXCLUDES:
            raise ValueError('Use at most 16 drop control exclusions')
        bounds = rectangle(item.get('bounds'))
        result.append(dict(id=ident if eligible else None, monitor=monitor, viewKey=key,
                           bounds=bounds, rect=rectangle(item.get('rect', bounds)),
                           excludeRects=[rectangle(rect) for rect in excluded], order=order, eligible=eligible, stackable=stackable))
    return result


class DragBridge(PreviewBridge):
    def update_targets(self, owner, targets, always=None):
        entries = []
        for target in targets:
            fields = ['monitor='+lua(target['monitor']), 'eligible='+lua(target['eligible']),
                      'stackable='+lua(target.get('stackable', False)), 'order='+lua(target['order']), 'bounds='+lua_rectangle(target['bounds']),
                      'rect='+lua_rectangle(target['rect']),
                      'excludeRects={'+','.join(lua_rectangle(r) for r in target['excludeRects'])+'}']
            if target.get('window'):
                fields.append('window={'+','.join(key+'='+lua(value) for key, value in target['window'].items())+'}')
            entries.append('{'+','.join(fields)+'}')
        policy = ''
        capabilities = 'info.capabilities.dragDrop==true'
        message = RELOAD_REQUIRED
        if always:
            binding = always['exitShortcut']
            chord = '{modmask='+lua(binding['modmask'])+',key='+lua(binding['key'])+'}' if binding else 'nil'
            policy = (',always={keyboard='+lua(always['keyboard'])+',followPointer='+lua(always.get('followPointer', False))+',fps='+lua(always['fps'])
                      +',fullscreen='+lua(always['fullscreen'])+',exitShortcut='+chord+'}')
            capabilities = 'info.capabilities.alwaysInteractive==true'
            if isinstance(always['fps'], str):
                capabilities += ' and info.capabilities.monitorFramePacing==true'
            if always.get('followPointer'):
                capabilities += ' and info.capabilities.followPointerFocus==true'
            message = 'Reload preview support in Window Stash Settings to use Always interactive previews'
            if 'raiseAck' in always:
                capabilities += ' and info.capabilities.previewStacking==true'
                policy += ',raiseAck='+lua(always['raiseAck'])
        numbers = ['dropRevision', 'targetRevision']
        strings = ['targetId']
        flags = ['dragActive']
        if always:
            numbers.append('alwaysRevision')
            strings.extend(('activeId', 'hoverId', 'keyboardMonitor', 'handoffId', 'handoffOwner', 'handoffMonitor', 'handoffReason'))
            flags.append('desktopFullscreenPending')
        fields = {name: 'tostring(tonumber(result.'+name+') or 0)' for name in numbers}
        fields.update({name: 'quote(result.'+name+')' for name in strings})
        fields.update({name: 'tostring(result.'+name+'==true)' for name in flags})
        code = (self.probe+'assert(info.capabilities and '+capabilities+' and type('+API+'.drag_targets)=="function" and type('+API
                + '.drag_release)=="function",'+lua(message)+')\n'
                + 'local result,err='+API+'.drag_targets({owner='+lua(owner)+policy+',targets={'
                + ','.join(entries)+'}});assert(result,err)\n'
                + 'local function quote(s) return '+lua('"')+'..tostring(s or ""):gsub('+lua('[%z\x01-\x1f\\"]')
                + ',function(c) return string.format('+lua('\\u%04x')+',string.byte(c)) end)..'+lua('"')+' end\n'
                + 'return "{"..'+('..","..'.join(lua(json.dumps(key)+':')+'..'+expr for key,expr in fields.items()))+'.."}"')
        data = json.loads(self.hypr.call('repl', code))
        if (not isinstance(data, dict) or any(type(data.get(name)) is not bool for name in flags)
                or any(type(data.get(name)) is not int or not 0 <= data[name] <= 9007199254740991 for name in numbers)
                or any(not isinstance(data.get(name), str) for name in strings)
                or any(data[name] and not re.fullmatch(r'[0-9a-f]{32}', data[name])
                       for name in strings if name.endswith(('Id', 'Owner')))):
            raise RuntimeError('Invalid native preview scene status')
        return data

    def release_targets(self, owner):
        self.hypr.eval('if hl.plugin and '+API+' and type('+API+'.drag_release)=="function" then '
                       +API+'.drag_release('+lua(owner)+') end')


class DragKeeper:
    def __init__(self, stash=None, bridge=None):
        self.stash = stash or Stash()
        self.bridge = bridge or DragBridge(self.stash.hypr)
        self.owner = uuid.uuid4().hex
        self.acquired = False
        self.registered = {}
        self.exit_chord = None
        self.exit_binding = None

    def always_policy(self, settings):
        if settings['floatingPreviewInteraction'] != 'always':
            return None
        chord = settings['floatingPreviewExitShortcut']
        if self.exit_chord != chord:
            _, self.exit_binding = exit_shortcut(chord, self.stash.hypr.read('binds') if chord else [])
            self.exit_chord = chord
        return dict(keyboard=settings['floatingPreviewKeyboard'] == 'click',
                    followPointer=settings['floatingPreviewKeyboard'] == 'click' and settings['floatingPreviewKeyboardFocus'] == 'hover',
                    fps=interaction_fps(settings),
                    fullscreen=settings['floatingPreviewFullscreen'], exitShortcut=self.exit_binding)

    def validated(self, targets, settings=None, *, always=False):
        settings = settings or self.stash.settings()
        if settings['presentation'] != 'previews' or settings['floatingPreviewInteraction'] not in ('on', 'always'):
            return []
        clients = self.stash.hypr.read('clients')
        monitors = self.stash.hypr.read('monitors')
        records = list(self.stash.state['windows'])
        wanted = [target['id'] for target in targets if target['eligible']]
        sources = {source['id']: source for source in preview_records(records, clients, wanted)}
        xwayland = {client.get('address') for client in clients if client.get('xwayland') is True}
        saved = {record['id']: record for record in records}
        result = []
        for target in targets:
            monitor = next((m for m in monitors if m['name'] == target['monitor']), None)
            if (not monitor or monitor.get('dpmsStatus') is False
                    or not all(monitor_contains(monitor, rect) for rect in
                               (target['bounds'], target['rect'], *target['excludeRects']))):
                continue
            source = sources.get(target['id'])
            if source and source['address'] in xwayland and not (always and settings['floatingPreviewInteraction'] == 'always'):
                source = None
            if source and settings['scope'] == 'workspace':
                record = saved.get(target['id'], {})
                active = monitor.get('activeWorkspace', {})
                active_key = workspace_key(active)
                if active_key is None or workspace_key(record.get('origin')) != active_key:
                    source = None
            # A stale foreground card remains a blocker, never a portal to a
            # different preview behind it. Native code rechecks exact identity.
            entry = {key: target[key] for key in ('monitor', 'bounds', 'rect', 'excludeRects', 'order')}
            entry['stackable'] = bool(always and target.get('stackable') and settings.get('floatingPreviewOverlap') == 'allow')
            entry['eligible'] = target['eligible'] and source is not None
            if entry['eligible']:
                entry['window'] = source
            result.append(entry)
        return result

    def sync(self, value):
        targets = targets_request(value)
        if not targets:
            self.close()
            return dict(state='idle', count=0, dragActive=False, targetId='', dropRevision=0, targetRevision=0)
        direct = value.get('always', False)
        if not self.acquired:
            with self.stash.locked():
                available = any(target['eligible'] for target in self.validated(targets, always=direct))
            if not available:
                return dict(state='idle', count=0, dragActive=False, targetId='', dropRevision=0, targetRevision=0)
        # Compilation happens outside the ledger lock; check everything again
        # while the lease acquisition is serialized with stash/fold commits.
        self.bridge.ensure()
        operation = self.bridge.operation() if isinstance(self.bridge, PreviewBridge) else contextlib.nullcontext()
        with operation, self.stash.locked():
            settings = self.stash.settings()
            fresh = self.validated(targets, settings, always=direct)
            if not fresh:
                self.close()
                return dict(state='idle', count=0, dragActive=False, targetId='', dropRevision=0, targetRevision=0)
            self.acquired = True
            always = self.always_policy(settings) if direct else None
            if always and settings.get('floatingPreviewOverlap') == 'allow':
                always['raiseAck'] = value.get('raiseAck', 0)
            status = self.bridge.update_targets(self.owner, fresh, always)
            if always:
                current = {(t['window']['id'], t['monitor']): t['window'] for t in fresh if t['eligible']}
                self.finish_handoff(status, current, settings)
                self.registered = current
                status['sceneOwner'] = self.owner
                status['followPointer'] = always['followPointer']
            else:
                self.registered.clear()
        return dict(state='ready', count=sum(t['eligible'] for t in fresh), **status)

    def finish_handoff(self, status, current, settings):
        # A dialog/fullscreen request may restore only the original window on
        # the output for which this worker actually held an input lease.
        ident, monitor = status.get('handoffId'), status.get('handoffMonitor')
        if not ident or status.get('handoffReason') not in RESTORE_REASONS:
            return
        identity = current.get((ident, monitor))
        owner = status.get('handoffOwner')
        if not owner or not identity or self.registered.get((ident, monitor)) != identity:
            return
        record = next(r for r in self.stash.state['windows'] if r['id'] == ident)
        # Restoring the last card removes the input scene. Its worker receives
        # SIGTERM at that point, while the window move and native fullscreen
        # handoff can still be in progress. Finish both before releasing it.
        previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
        try:
            result = self.stash.restore(ident, to=settings['restoreDestination'], monitor=monitor,
                                        expected=dict(record, stableId=identity['stable_id']),
                                        handoff_owner=owner if status.get('desktopFullscreenPending') else None)
            if result.get('action') == 'restored':
                self.bridge.interaction_handoff(owner)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)

    def close(self):
        self.registered.clear()
        if self.acquired:
            try:
                self.bridge.release_targets(self.owner)
            finally:
                self.acquired = False


def run_loop(stream, keeper, emit):
    buffer, wanted, received, previous = b'', None, False, None
    try:
        while True:
            readable, _, _ = select.select([stream], [], [], RENEW_SECONDS)
            if readable:
                chunk = os.read(stream.fileno(), 8192)
                if not chunk:
                    return 0
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    if len(line) > MAX_REQUEST:
                        raise ValueError('Preview drop request exceeded the input limit')
                    value = json.loads(line)
                    targets_request(value)
                    wanted, received = value, True
                if len(buffer) > MAX_REQUEST:
                    raise ValueError('Preview drop request exceeded the input limit')
            if received:
                state = keeper.sync(wanted)
                if state != previous:
                    emit(state)
                    previous = state
    finally:
        keeper.close()


def main():
    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        return run_loop(sys.stdin.buffer, DragKeeper(), lambda value: print(json.dumps(value), flush=True))
    except (OSError, RuntimeError, ValueError) as error:
        print(json.dumps(dict(state='unavailable', error=str(error))), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
