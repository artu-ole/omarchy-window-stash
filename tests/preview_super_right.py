#!/usr/bin/env python3
"""Real Super+right preview resizing in an explicitly disposable desktop.

Uses physical virtual-seat modifiers/buttons with the stock compositor resize
binding active. Both isolation markers are required before any input is sent.
"""
import copy
import json
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import tempfile
import time

from live import command, configure, h, shell, wait
from bridge import BridgeManager
from desktop_test import desktop_test
from floating_preview_aspect import allocation, pause_captures, shaped, spawn
from floating_preview_layouts import ledger
from floating_previews import card, drain, park, seed
from interactive_bridge import events, native_status, scroll
from interactive_previews import active, source_click, start, stopped
from interactive_super_click import super_gesture
from native_session import NativeSession
from preview import API, PreviewBridge
from preview_interactive_resize import assert_handles, mapped_click, native_owner
from stash import SPECIAL


@contextmanager
def stock_resize_binding():
    name = '__window_stash_super_right_proof_'+str(os.getpid())
    h.eval('_G.'+name+'=hl.bind("SUPER + mouse:273",hl.dsp.window.resize(),'
           '{mouse=true,description="Window Stash isolated Super right proof"})')
    try:
        yield
    finally:
        h.eval('local b=_G.'+name+';if b then b:set_enabled(false);_G.'+name+'=nil end')


def counts(log):
    return len(events(log, 'press')), len(events(log, 'release'))


def private(session, record, saved):
    value = h.client(record['address'])
    assert value and value['workspace']['name'] == SPECIAL and value['floating'], \
        'Super+right resize restored or retiled the source'
    assert value['pid'] == record['pid'] and value['stableId'] == record['stableId'] and record['tag'] in value['tags'], \
        'Super+right resize lost the exact stashed source'
    assert ledger(record) == saved, 'Super+right resize rewrote original restoration metadata'
    assert h.read('activeworkspace')['id'] == session.surface()['workspaceId'] == record['origin']['id'], \
        'Super+right resize switched the visible workspace'


def point(value, corner):
    return (value['x']+value['width']*(.25 if 'left' in corner else .75),
            value['y']+value['height']*(.30 if 'top' in corner else .70))


def geometry(address):
    value = h.client(address)
    return {key: copy.deepcopy(value[key]) for key in ('workspace', 'at', 'size', 'floating')}


def resize_cursor():
    raw = h.call('repl', 'local s='+API+'.status();return \'{"active":\'..tostring(s.resizeCursorActive==true)'
                 +'..\',"serial":\'..tostring(s.resizeCursorSerial or 0)..\',"shape":"\'..(s.resizeCursorShape or "")..\'"}\'')
    value = json.loads(raw)
    return json.loads(value) if isinstance(value, str) else value


def cursor_cleared():
    value = resize_cursor()
    return not value['active'] and value['serial'] == 0 and value['shape'] == ''


def cursor_matches(serial, shape):
    value = resize_cursor()
    return value['active'] and value['serial'] == serial and value['shape'] == shape


def modifier():
    # A focused source receives the real Super key press, so cleanup must keep
    # its matching physical release while the resize starts a fresh input owner.
    return subprocess.Popen(['wtype', '-s', '100', '-P', 'Super_L', '-M', 'logo',
                             '-s', '2200', '-m', 'logo', '-p', 'Super_L', '-s', '100'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def zoom(session, record, steps, hover_focus=False):
    before = shaped(session, record)
    original = h.client(record['address'])['size']
    request = active(record)
    session.move(*point(before, 'bottom-right'))
    if hover_focus:
        wait(lambda: shell('status')['previewDrops']['status'].get('activeId') == record['id'],
             'The preview did not acquire hover focus before zoom')
    held = modifier()
    try:
        time.sleep(.3)
        for _ in range(abs(steps)):
            scroll(session.pointer, -15 if steps > 0 else 15)
            time.sleep(.025)
    finally:
        held.wait(timeout=4)
    after = shaped(session, record)
    size = h.client(record['address'])['size']
    assert before['rect'] == after['rect'], 'Super+scroll changed the outer frame'
    assert abs(size[0] - original[0]/1.05**steps) <= 2, ('Zoom lost wheel steps', original, size)
    if request:
        wait(lambda: (current := active(record)) and current['request']['serial'] > request['request']['serial'],
             'Zoom did not resume the interactive preview')


def resize(session, record, log, corner, dx, dy, *, expected=True,
           jump=False, modifier_first=False, cancel=False):
    before = shaped(session, record)
    request = active(record)
    owner = native_owner() if request else None
    clicks = counts(log)
    assert cursor_cleared(), 'A previous preview resize retained its native cursor'
    expected_shape = 'nwse-resize' if corner in ('top-left', 'bottom-right') else 'nesw-resize'
    x, y = point(before, corner)
    session.move(x-1, y);session.move(x, y)
    held = modifier()
    try:
        time.sleep(.3)
        session.pointer.button(True, 273)
        try:
            if expected:
                wait(lambda: (value := card(session, record)) and value['resizing'],
                     'Super+right content press did not acquire preview resizing')
                if request:
                    wait(stopped, 'Super+right resize did not acknowledge the old input owner stopping')
                    assert not native_status(owner)['active'], 'Super+right resize retained its old input owner'
                assert BridgeManager(h).native()['pendingButtons'] > 0, \
                    'Held Super+right press was missing from the native reload barrier'
                cursor = wait(lambda: (value := resize_cursor()) and value['active']
                              and value['serial'] > 0 and value['shape'] == expected_shape and value,
                              'Accepted Super+right resize did not show its quadrant resize cursor')
                cursor_serial = cursor['serial']
            else:
                assert cursor_cleared(), 'Locked/preset preview acquired a native resize cursor'
            steps = (1,) if jump else range(1, 9)
            for step in steps:
                fraction = 1 if jump else step/8
                session.move(x+dx*fraction, y+dy*fraction)
                time.sleep(.025)
                if expected:
                    assert cursor_matches(cursor_serial, expected_shape), \
                        'Super+right resize lost its cursor while moving beyond the original input mask'
                else:
                    assert cursor_cleared(), 'Locked/preset movement acquired a native resize cursor'
            if expected:
                value = wait(lambda: (value := card(session, record)) and value['resizing']
                             and abs(value['width']-before['width']) > 4
                             and abs(value['height']-before['height']) > 4 and value,
                             'Super+right drag did not independently resize both axes')
                assert not value['geometryReady'], 'Held Super+right resize advertised ready application input'
            if cancel:
                configure('presentation', 'dock')
                wait(lambda: not session.surface()['floatingPreviews']['present'],
                     'Hiding a resizing preview did not end its visible gesture')
                wait(cursor_cleared, 'Hiding a preview left its resize cursor active while the button was held')
            if modifier_first:
                held.wait(timeout=4)
                if expected and not cancel:
                    assert cursor_matches(cursor_serial, expected_shape), \
                        'Releasing Super before the resize button cleared its cursor too early'
            assert counts(log) == clicks, 'Super+right management press leaked into the source application'
        finally:
            session.pointer.button(False, 273)
    finally:
        held.wait(timeout=4)
    wait(lambda: BridgeManager(h).native()['pendingButtons'] == 0
         and BridgeManager(h).native()['pendingKeys'] == 0,
         'Super+right release retained a stale physical input filter')
    wait(cursor_cleared, 'Matching right-button release left a native resize cursor active')
    if cancel:
        configure('presentation', 'previews')
        wait(stopped, 'Hidden-preview cancellation resumed source input')
        after = shaped(session, record)
        assert not after['resizing'] and not after['interaction'].get('resizeResumePending'), \
            'Canceled Super+right resize retained a continuation'
        assert counts(log) == clicks, 'Canceled Super+right release leaked into the source application'
        return before, after
    if request and expected:
        wait(lambda: (current := active(record)) and current['request']['serial'] > request['request']['serial'],
             'Super+right resize did not resume the same miniature with a fresh input owner', timeout=15)
        assert native_owner() != owner, 'Super+right resize reused its old native input owner'
    after = shaped(session, record)
    drain()
    assert counts(log) == clicks, 'Super+right management forwarded a pointer pair to the application'
    assert not session.menu()['opened'], 'Super+right management also opened the context menu'
    if expected:
        expected_width = before['width']+(-dx if 'left' in corner else dx)
        expected_height = before['height']+(-dy if 'top' in corner else dy)
        assert abs(after['width']-expected_width) <= 3 and abs(after['height']-expected_height) <= 3, \
            ('Super+right resize lost independent pointer axes', corner, before['rect'], after['rect'])
        for origin, length, side in (('x', 'width', 'left'), ('y', 'height', 'top')):
            old_anchor = before[origin]+(before[length] if side in corner else 0)
            new_anchor = after[origin]+(after[length] if side in corner else 0)
            assert abs(old_anchor-new_anchor) <= 2, \
                ('Super+right resize moved its opposite corner', corner, before['rect'], after['rect'])
        assert abs(after['aspectOverride']-before['imageRect']['width']/before['imageRect']['height']) > .015, \
            'Super+right drag retained the original proportions'
        assert after['geometryReady'] and after['image']['hasContent'], \
            'Super+right resize did not produce a fresh committed preview'
    else:
        assert all(abs(after[name]-before[name]) < 1 for name in ('x', 'y', 'width', 'height')), \
            ('Locked/preset preview accepted Super+right resize', before['rect'], after['rect'])
    return before, after


@desktop_test('Isolated Super+right floating-preview resizing')
def main():
    assert os.environ.get('WINDOW_STASH_ISOLATED_TEST') == '1' and (Path.home()/'.window-stash-isolated').is_file(), \
        'Refusing Super+right input outside an explicitly disposable compositor'
    assert not command('list')['windows'], 'Super+right proof requires an empty disposable stash'
    PreviewBridge(h).ensure()
    manager = BridgeManager(h)
    assert manager.native()['fingerprint'] == manager.build(manager.commit())['fingerprint'], \
        'Super+right proof requires the current native build'
    h.eval('assert('+API+'.status().capabilities.superRightResize==true)')
    h.eval('assert('+API+'.status().capabilities.superScrollZoom==true)')
    h.eval('assert('+API+'.status().capabilities.resizeCursor==true)')
    h.dispatch('focus', monitor='HEADLESS-1')
    with tempfile.TemporaryDirectory(prefix='stash-super-right-') as temporary, NativeSession() as session, stock_resize_binding():
        try:
            for key, value in dict(presentation='previews', scope='workspace', grouping='window',
                                   floatingPreviewInteraction='off', floatingPreviewInteractionResize='off',
                                   floatingPreviewActivation='explicit', floatingPreviewKeyboard='mouse',
                                   floatingPreviewControls='hover', floatingPreviewUpdate='still',
                                   floatingPreviewResizeRate='realtime', floatingPreviewSizing='free',
                                   floatingPreviewTitles='hidden', floatingPreviewFrame='hidden', floatingPreviewLock='unlocked',
                                   floatingPlacement='free', dragMotion='direct', livePreviewCompatibility='standard',
                                   hoverPreview='off', animations='off', iconOpacity=100).items():
                configure(key, value)
            log = Path(temporary)/'source.jsonl'
            address = spawn(session, log, app='org.windowstash.SuperRightFixture')
            original = geometry(address)
            record = park(session, address)
            seed(session, record, 400, 300, 360)
            witness, _ = session.spawn(app='org.windowstash.SuperRightWitness')
            h.dispatch('window.float', window='address:'+witness, action='on')
            h.dispatch('window.resize', window='address:'+witness, x=1100, y=800, relative=False)
            h.dispatch('window.move', window='address:'+witness,
                       x=session.monitor['x']+40, y=session.monitor['y']+50, relative=False)
            witness_geometry = geometry(witness)
            saved = ledger(record)
            wait(lambda: (status := shell('status')['previewShortcut']['status'])
                 and status.get('rightResize') and status.get('resizeCursor'),
                 'View-only previews did not prepare native Super+right resize/cursor support', timeout=15)

            for corner, dx, dy, jump, modifier_first in (
                    ('bottom-right', 190, 18, True, False),
                    ('top-left', -55, -80, False, False),
                    ('top-right', 35, -15, False, True),
                    ('bottom-left', -35, 70, False, False)):
                resize(session, record, log, corner, dx, dy, jump=jump, modifier_first=modifier_first)
                allocation(log, record)
                private(session, record, saved)
                assert geometry(witness) == witness_geometry, \
                    'Super+right preview drag reached the underlying desktop resize binding'
                assert stopped(), 'View-only Super+right resize unexpectedly entered application interaction'
                print('PASS real Super+right and quadrant cursor', corner, 'jump', jump, 'modifier-first', modifier_first, flush=True)

            for setting, value, restore in (('floatingPreviewLock', 'locked', 'unlocked'),
                                             ('floatingPreviewSizing', 'preset', 'free')):
                configure(setting, value)
                resize(session, record, log, 'bottom-right', 35, 12, expected=False)
                private(session, record, saved)
                assert geometry(witness) == witness_geometry, 'Unavailable preview resize reached a public window'
                configure(setting, restore)
            print('PASS locked/preset previews reject modifier resizing/cursors without desktop fallthrough', flush=True)

            value = shaped(session, record)
            session.click(value['imageRect'], button=273)
            wait(lambda: session.menu()['opened'], 'Ordinary right-click no longer opens the preview menu')
            shell('dismiss');wait(lambda: not session.menu()['opened'], 'Preview context menu did not dismiss')
            private(session, record, saved)

            # The stock binding must remain functional away from any preview.
            h.dispatch('focus', window='address:'+witness)
            super_gesture(session, {'x':70, 'y':90, 'width':70, 'height':70}, dx=-55, dy=-35, button=273)
            assert cursor_cleared(), 'Public floating-window resizing acquired the preview-owned cursor override'
            wait(lambda: h.client(witness)['size'] != witness_geometry['size'],
                 'Super+right resizing outside a preview stopped working')
            h.dispatch('window.resize', window='address:'+witness,
                       x=witness_geometry['size'][0], y=witness_geometry['size'][1], relative=False)
            h.dispatch('window.move', window='address:'+witness,
                       x=witness_geometry['at'][0], y=witness_geometry['at'][1], relative=False)
            wait(lambda: geometry(witness) == witness_geometry, 'Public witness did not return to its fixture geometry')
            print('PASS ordinary preview context menus and public floating-window Super+right resizing', flush=True)

            configure('floatingPreviewInteraction', 'always')
            configure('floatingPreviewKeyboard', 'click')
            configure('floatingPreviewKeyboardFocus', 'hover')
            wait(lambda: shell('status')['previewDrops']['status'].get('sceneOwner'),
                 'Always-input scene was not ready for the first resize')
            assert_handles(session, shaped(session, record), enabled=False)
            zoom(session, record, -1, hover_focus=True)
            configure('floatingPreviewKeyboardFocus', 'click')
            zoom(session, record, -2)
            resize(session, record, log, 'top-right', 40, -35)
            assert_handles(session, shaped(session, record), enabled=False)
            mapped_click(session, record, log, always=True)
            private(session, record, saved)
            assert geometry(witness) == witness_geometry, 'Always resize reached the underlying desktop window'
            print('PASS Always Super+right from content with hidden handles, directional cursor and first click at resized coordinates', flush=True)

            configure('floatingPreviewInteraction', 'on')
            start(session, record)
            zoom(session, record, 2)
            assert_handles(session, shaped(session, record), enabled=False)
            mapped_click(session, record, log)
            wait(lambda: active(record)['status'].get('status', {}).get('keyboardFocused'),
                 'Interactive fixture did not acquire keyboard focus')
            resize(session, record, log, 'bottom-right', 65, 12)
            mapped_click(session, record, log)
            assert_handles(session, shaped(session, record), enabled=False)
            private(session, record, saved)
            assert geometry(witness) == witness_geometry, 'Interactive modifier resize reached a public window'
            print('PASS keyboard-focused content resize with hidden handles, physical cleanup and fresh-owner resumption', flush=True)

            # Hide while the physical resize button remains down. Cleanup must
            # preserve its release filter, then abandon automatic resumption.
            resize(session, record, log, 'top-left', -25, -45, cancel=True)
            private(session, record, saved)
            print('PASS hidden-preview cancellation drains held input without app clicks or input resumption', flush=True)
            command('restore', record['id'], '--to', 'original')
            wait(lambda: all(item['id'] != record['id'] for item in command('list')['windows']),
                 'Super+right source did not fully restore')
            assert geometry(address) == original, 'Super+right resizing changed original full-window restoration'
            assert not shell('status')['error'], shell('status')['error']
            print('PASS exact original restoration after view-only and interactive Super+right resizing', flush=True)
        finally:
            pause_captures(session)


if __name__ == '__main__':
    main()
