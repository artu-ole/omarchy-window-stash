#!/usr/bin/env python3
"""Renew verified preview drop regions; Wayland carries the actual drag payload."""
import contextlib
import json
import os
import re
import select
import signal
import sys
import uuid

sys.dont_write_bytecode = True
from interaction import lua_rectangle, monitor_contains, rectangle
from preview import API, PreviewBridge, preview_records
from stash import Stash, lua

MAX_TARGETS = 128
MAX_EXCLUDES = 16
MAX_REQUEST = 262144
RENEW_SECONDS = .5
RELOAD_REQUIRED = 'Reload preview support in Window Stash Settings to use file drag and drop'


def targets_request(value):
    if value is None:
        return []
    if not isinstance(value, dict) or set(value) != {'targets'}:
        raise ValueError('Use a preview drop-target scene or null')
    targets = value['targets']
    if not isinstance(targets, list) or len(targets) > MAX_TARGETS:
        raise ValueError('A preview drop scene accepts at most 128 regions')
    result, keys = [], set()
    for item in targets:
        allowed = {'id', 'monitor', 'viewKey', 'bounds', 'rect', 'excludeRects', 'order', 'eligible'}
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
        ident = item.get('id')
        if eligible and (not isinstance(ident, str) or not re.fullmatch(r'[0-9a-f]{32}', ident)):
            raise ValueError('An eligible drop target needs an exact stash record ID')
        excluded = item.get('excludeRects', [])
        if not isinstance(excluded, list) or len(excluded) > MAX_EXCLUDES:
            raise ValueError('Use at most 16 drop control exclusions')
        bounds = rectangle(item.get('bounds'))
        result.append(dict(id=ident if eligible else None, monitor=monitor, viewKey=key,
                           bounds=bounds, rect=rectangle(item.get('rect', bounds)),
                           excludeRects=[rectangle(rect) for rect in excluded], order=order, eligible=eligible))
    return result


class DragBridge(PreviewBridge):
    def update_targets(self, owner, targets):
        entries = []
        for target in targets:
            fields = ['monitor='+lua(target['monitor']), 'eligible='+lua(target['eligible']),
                      'order='+lua(target['order']), 'bounds='+lua_rectangle(target['bounds']),
                      'rect='+lua_rectangle(target['rect']),
                      'excludeRects={'+','.join(lua_rectangle(r) for r in target['excludeRects'])+'}']
            if target.get('window'):
                fields.append('window={'+','.join(key+'='+lua(value) for key, value in target['window'].items())+'}')
            entries.append('{'+','.join(fields)+'}')
        code = (self.probe+'assert(info.capabilities and info.capabilities.dragDrop==true and type('+API+'.drag_targets)=="function" and type('+API
                + '.drag_release)=="function",'+lua(RELOAD_REQUIRED)+')\n'
                + 'local result,err='+API+'.drag_targets({owner='+lua(owner)+',targets={'
                + ','.join(entries)+'}});assert(result,err)\n'
                + 'local function quote(s) return "\\\""..tostring(s or ""):gsub("[\\\\\\\"%c]",function(c) return string.format("\\\\u%04x",string.byte(c)) end).."\\\"" end\n'
                + 'return "{\\\"dragActive\\\":"..tostring(result.dragActive==true)'
                + '..",\\\"targetId\\\":"..quote(result.targetId)'
                + '..",\\\"dropRevision\\\":"..tostring(tonumber(result.dropRevision) or 0)'
                + '..",\\\"targetRevision\\\":"..tostring(tonumber(result.targetRevision) or 0).."}"')
        data = json.loads(self.hypr.call('repl', code))
        if (not isinstance(data, dict) or type(data.get('dragActive')) is not bool
                or not isinstance(data.get('targetId'), str)
                or (data['targetId'] and not re.fullmatch(r'[0-9a-f]{32}', data['targetId']))
                or any(type(data.get(name)) is not int or not 0 <= data[name] <= 9007199254740991
                       for name in ('dropRevision', 'targetRevision'))):
            raise RuntimeError('Invalid native preview drop status')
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

    def validated(self, targets):
        settings = self.stash.settings()
        if settings['presentation'] != 'previews' or settings['floatingPreviewInteraction'] != 'on':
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
            if source and source['address'] in xwayland:
                source = None
            if source and settings['scope'] == 'workspace':
                record = saved.get(target['id'], {})
                active = monitor.get('activeWorkspace', {})
                if (not isinstance(record.get('origin'), dict) or type(active.get('id')) is not int
                        or record['origin'].get('id') != active['id']):
                    source = None
            # A stale foreground card remains a blocker, never a portal to a
            # different preview behind it. Native code rechecks exact identity.
            entry = {key: target[key] for key in ('monitor', 'bounds', 'rect', 'excludeRects', 'order')}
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
        if not self.acquired:
            with self.stash.locked():
                available = any(target['eligible'] for target in self.validated(targets))
            if not available:
                return dict(state='idle', count=0, dragActive=False, targetId='', dropRevision=0, targetRevision=0)
        # Compilation happens outside the ledger lock; check everything again
        # while the lease acquisition is serialized with stash/fold commits.
        self.bridge.ensure()
        operation = self.bridge.operation() if isinstance(self.bridge, PreviewBridge) else contextlib.nullcontext()
        with operation, self.stash.locked():
            fresh = self.validated(targets)
            if not fresh:
                self.close()
                return dict(state='idle', count=0, dragActive=False, targetId='', dropRevision=0, targetRevision=0)
            self.acquired = True
            status = self.bridge.update_targets(self.owner, fresh)
        return dict(state='ready', count=sum(t['eligible'] for t in fresh), **status)

    def close(self):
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
