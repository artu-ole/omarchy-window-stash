#!/usr/bin/env python3
"""Exercise always-interactive floating previews with two real GTK clients."""
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

from desktop_test import desktop_test
from floating_previews import card, park, ready, seed
from interactive_bridge import events, native_status, scroll, spawn_fixture
from interactive_groups import click_source, close_expansion, expand
from interactive_keyboard import key_count, source_geometry
from interactive_previews import assert_source, source_click
from live import command, configure, h, shell, wait
from drag import DragBridge
from native_session import NativeSession
from preview import API, preview_records
from stash import lua


def center(session, record):
    image = ready(session, record)['imageRect']
    return image['x'] + image['width']/2, image['y'] + image['height']/2


def count(log, event):
    return len(events(log, event))


def click(session, point):
    session.move(*point)
    session.pointer.button(True)
    session.pointer.button(False)


def scene_ready(records):
    scene = shell('status')['previewDrops']
    assert not scene['error'], scene['error']
    ids = {target.get('id') for target in scene['targets'] if target['eligible']}
    return scene['status'].get('sceneOwner') and all(record['id'] in ids for record in records)


def focused_previews(session):
    view = session.surface()['floatingPreviews']
    return [card['recordId'] for card in view['cards'] + view['tiles'] if card['interaction']['keyboardFocused']]


def cross_with_chord(session, destination, origin_log, destination_log, before_focus, after_focus):
    ctrl = key_count(origin_log, 'Control_L', 'root-key')
    f8 = key_count(origin_log, 'F8', 'root-key')
    other = key_count(destination_log, 'F8', 'root-key')
    with subprocess.Popen(['wtype', '-s', '100', '-P', 'Control_L', '-M', 'ctrl', '-s', '1000',
                           '-k', 'F8', '-m', 'ctrl', '-p', 'Control_L', '-s', '100']) as held:
        wait(lambda: key_count(origin_log, 'Control_L', 'root-key') > ctrl, 'The chord did not begin at its origin')
        session.move(*destination)
        assert focused_previews(session) == before_focus, 'Pointer motion split a held chord between windows'
        held.wait(timeout=4)
    wait(lambda: key_count(origin_log, 'F8', 'root-key') == f8 + 1 and key_count(destination_log, 'F8', 'root-key') == other,
         'The second key of the held chord changed windows')
    wait(lambda: focused_previews(session) == after_focus, 'Releasing the chord did not reconcile focus at the stationary pointer')


def check_overlap(session, a, b, first_log, second_log):
    configure('floatingPreviewOverlap', 'allow')
    seed(session, b, 270, 160, 280)
    first, second = [ready(session, record)['imageRect'] for record in (a, b)]
    shared_x = (second['x'] + first['x'] + first['width']) / 2
    assert second['x'] < shared_x < first['x'] + first['width']
    y = max(first['y'],second['y']) + min(first['height'],second['height'])*.55
    exposed_a = ((first['x']+second['x'])/2, y)
    exposed_b = ((first['x']+first['width']+second['x']+second['width'])/2, y)

    def above(front, back):
        targets = {v['id']:v['order'] for v in shell('status')['previewDrops']['targets'] if v['eligible']}
        return (targets.get(front['id'], -1) > targets.get(back['id'], -1)
                and card(session, front)['z'] > card(session, back)['z'])

    def routed(point, log):
        before = count(log, 'release')
        click(session, point)
        wait(lambda: count(log, 'release') == before+1, 'Click did not reach the visibly frontmost preview')

    for front, back, exposed, front_log, back_log, back_point in (
            (a, b, exposed_a, first_log, second_log, exposed_b),
            (b, a, exposed_b, second_log, first_log, exposed_a)):
        routed(exposed, front_log)
        wait(lambda: above(front, back), 'Press did not persistently raise the preview on its monitor')
        count_before = count(back_log, 'scroll')
        session.move(*back_point)
        scroll(session.pointer)
        wait(lambda: count(back_log, 'scroll') > count_before, 'Uncovered rear preview did not receive scroll')
        assert above(front, back), 'Hovering or scrolling a rear card raised it'
        routed((shared_x, y), front_log)
    # Deliberately keep publishing the old z order in a separate, higher
    # priority lease. The real QML worker cannot acknowledge this owner's press.
    # This deterministically reproduces a fast second click beating its IPC.
    windows = {w['id']:w for w in preview_records([a, b], h.read('clients'), [a['id'], b['id']])}
    regions = {t['id']:t for t in shell('status')['previewDrops']['targets'] if t['eligible']}
    targets = [dict(regions[r['id']], window=windows[r['id']], order=10000+i, stackable=True)
               for i, r in enumerate((a, b))]
    bridge, owner = DragBridge(h), uuid.uuid4().hex
    policy = dict(keyboard=False, fps=30, fullscreen='preview', exitShortcut=None, raiseAck=0)
    try:
        bridge.update_targets(owner, targets, policy)
        first_before, second_before = count(first_log, 'release'), count(second_log, 'release')
        click(session, exposed_a)
        click(session, (shared_x, y))
        wait(lambda: count(first_log, 'release') == first_before+2, 'Fast second press raced preview stacking', timeout=2)
        assert count(second_log, 'release') == second_before
        bridge.update_targets(owner, targets, policy)
        routed((shared_x, y), first_log)
        # Releasing a held app drag in B's exposed area still belongs to A.
        first_before = count(first_log, 'release')
        session.move(shared_x, y)
        session.pointer.button(True)
        try:
            session.move(*exposed_b)
        finally:
            session.pointer.button(False)
        wait(lambda: count(first_log, 'release') == first_before+1, 'Stack promotion interrupted the held drag', timeout=2)
        assert count(second_log, 'release') == second_before
        # A later acknowledged snapshot may legitimately place B on top.
        bridge.update_targets(owner, targets, dict(policy, raiseAck=9007199254740991))
        routed((shared_x, y), second_log)
    finally:
        bridge.release_targets(owner)
    seed(session, b, 540, 160, 280)
    configure('floatingPreviewOverlap', 'prevent')
    print('PASS overlapping app input, persistent click-to-front, independent hover and wheel routing', flush=True)


def check_stale_scene(session, records, logs):
    a, b = records
    windows = {w['id']: w for w in preview_records(records, h.read('clients'), [a['id'], b['id']])}
    regions = {t['id']: t for t in shell('status')['previewDrops']['targets'] if t['eligible']}
    targets = [dict(regions[r['id']], window=windows[r['id']], order=10000) for r in records]
    bridge, owner = DragBridge(h), uuid.uuid4().hex
    policy = dict(keyboard=False, fps=30, fullscreen='preview', exitShortcut=None)
    # Simulate the window closing after the controller validated its snapshot.
    # A lower scene still grants input to A, so its stale foreground must block.
    targets[0]['window'] = dict(targets[0]['window'], stable_id=hex(int(windows[a['id']]['stable_id'], 16)+1))
    targets.append(dict(targets[1], monitor='removed-output-'+owner))
    try:
        # A disappeared output is harmless, but malformed geometry must still fail.
        h.eval('local _,err='+API+'.drag_targets({owner='+lua(owner)+',targets={{monitor='+lua('removed-output-'+owner)
               +',bounds={x=0,y=0,width=-1,height=1}}}});assert(err=="Invalid rectangle dimensions",err)')
        bridge.update_targets(owner, targets, policy)
        a_count, b_count = [count(path, 'press') for path in logs]
        click(session, center(session, a))
        click(session, center(session, b))
        wait(lambda: count(logs[1], 'press') == b_count+1, 'A stale sibling disabled the valid preview')
        assert count(logs[0], 'press') == a_count, 'A stale foreground card passed its click to the scene beneath'
    finally:
        bridge.release_targets(owner)


@desktop_test('Isolated always-interactive floating previews')
def main():
    assert os.environ.get('WINDOW_STASH_ISOLATED_TEST') == '1' and (Path.home()/'.window-stash-isolated').is_file(), \
        'Run only in the explicit disposable compositor'
    assert not command('list')['windows'], 'Always-interactive acceptance requires an empty disposable stash'
    with tempfile.TemporaryDirectory(prefix='stash-always-') as temporary, NativeSession() as session:
        for key, value in dict(presentation='previews', floatingPreviewInteraction='always',
                               floatingPreviewKeyboard='click', floatingPreviewKeyboardFocus='click', floatingPreviewExitShortcut='CTRL + ALT + Escape',
                               floatingPreviewControls='hover', floatingPreviewUpdate='still', floatingPreviewInteractionResize='off',
                               floatingPreviewActivation='explicit', floatingPreviewSizing='free', floatingPreviewLock='unlocked',
                               floatingPreviewTitles='hidden', floatingPreviewFrame='hidden', floatingPlacement='free',
                               dragMotion='direct', animations='off', restoreDestination='original').items():
            configure(key, value)
        first_log, second_log, public_log = (Path(temporary)/name for name in ('first.jsonl', 'second.jsonl', 'public.jsonl'))
        first, second, public = (spawn_fixture(session, log) for log in (first_log, second_log, public_log))
        h.dispatch('window.move', window='address:'+public, x=session.monitor['x']+20, y=session.monitor['y']+40, relative=False)
        original = [source_geometry(address) for address in (first, second)]
        a, b = [park(session, address) for address in (first, second)]
        seed(session, a, 130, 160, 280)
        seed(session, b, 540, 160, 280)
        hidden = [source_geometry(address) for address in (first, second)]
        h.dispatch('focus', window='address:'+public)
        outside = (90, 350)
        session.move(*outside)
        wait(lambda: scene_ready((a, b)), 'Two eligible preview targets failed to register', timeout=150)
        check_stale_scene(session, [a, b], [first_log, second_log])
        check_overlap(session, a, b, first_log, second_log)
        click(session, outside)
        a_point, b_point = center(session, a), center(session, b)
        presses, releases = count(first_log, 'press'), count(first_log, 'release')
        click(session, a_point)
        wait(lambda: count(first_log, 'release') > releases, 'The first content click did not reach A')
        assert (count(first_log, 'press'), count(first_log, 'release')) == (presses+1, releases+1)
        session.keys('a')
        wait(lambda: key_count(first_log, 'a') == 1, 'Typing after the first click did not reach A')

        entered, scrolled = count(second_log, 'enter'), count(second_log, 'scroll')
        session.move(*b_point)
        wait(lambda: count(second_log, 'enter') > entered, 'Hover did not enter B while A had keyboard focus')
        scroll(session.pointer)
        wait(lambda: count(second_log, 'scroll') > scrolled, 'The first wheel event did not reach B')
        session.keys('b')
        wait(lambda: key_count(first_log, 'b') == 1, 'Hovering or scrolling B stole typing from A')
        assert key_count(second_log, 'b') == 0
        wait(lambda: focused_previews(session) == [a['id']], 'Hovering B moved the keyboard focus indicator off A')
        click(session, b_point)
        session.keys('c')
        wait(lambda: key_count(second_log, 'c') == 1, 'Clicking B did not transfer typing to B')
        assert key_count(first_log, 'c') == 0
        wait(lambda: focused_previews(session) == [b['id']], 'Keyboard focus indicator did not follow typing into B')
        escapes = key_count(second_log, 'Escape')
        session.keys('-M', 'ctrl', '-M', 'alt', '-k', 'Escape', '-m', 'alt', '-m', 'ctrl')
        session.keys('d')
        wait(lambda: key_count(public_log, 'd') == 1, 'Exiting preview focus did not return typing to the ordinary window')
        wait(lambda: not focused_previews(session), 'Exiting keyboard interaction left the focus indicator visible')
        assert key_count(second_log, 'd') == 0 and key_count(second_log, 'Escape') == escapes
        print('PASS first-click delivery, hover/scroll routing, independent keyboard focus and configurable exit', flush=True)

        releases = count(first_log, 'release')
        b_presses, b_releases = count(second_log, 'press'), count(second_log, 'release')
        session.move(*a_point)
        session.pointer.button(True)
        try:
            wait(lambda: count(first_log, 'press') == presses+2, 'The first drag press after exit was lost')
            session.move(*b_point)
            try:
                wait(lambda: any(event['dragging'] and event['x'] > hidden[0][2][0]-2 for event in events(first_log, 'motion')),
                     'A did not receive held motion outside its preview')
            except AssertionError:
                print('Held preview drag:', native_status(''), 'A:', a_point, hidden[0], events(first_log)[-18:],
                      'B:', b_point, events(second_log)[-8:], 'registered:', shell('status')['previewDrops'], flush=True)
                raise
        finally:
            session.pointer.button(False)
        wait(lambda: count(first_log, 'release') == releases+1, 'A did not receive the matching drag release')
        assert (count(second_log, 'press'), count(second_log, 'release')) == (b_presses, b_releases)
        public_presses = count(public_log, 'press')
        click(session, outside)
        session.keys('e')
        wait(lambda: key_count(public_log, 'e') == 1, 'An outside click did not release preview keyboard focus')
        assert count(public_log, 'press') == public_presses+1 and key_count(first_log, 'e') == 0
        for record, geometry in zip((a, b), hidden):
            assert_source(record, geometry)
        print('PASS implicit app grab across previews, outside-click routing and unchanged parked geometry', flush=True)

        assert not focused_previews(session), 'Outside click left keyboard focus in the stash'
        session.move(*a_point)
        wait(lambda: shell('status')['previewDrops']['status'].get('hoverId') == a['id'], 'A did not receive pointer entry in click-focus mode')
        assert not focused_previews(session), 'On-click policy granted keyboard focus on hover'
        configure('floatingPreviewKeyboardFocus', 'hover')
        wait(lambda: shell('status')['previewDrops']['status'].get('followPointer'), 'Follow-pointer policy did not reach the bridge')
        wait(lambda: focused_previews(session) == [a['id']], 'Publishing hover focus missed the pointer already resting over A')
        session.keys('g')
        wait(lambda: key_count(first_log, 'g') == 1, 'Typing after pointer entry did not reach A')
        session.pointer.button(True)
        try:
            session.move(*b_point)
            assert focused_previews(session) == [a['id']], 'Held app drag transferred keyboard focus to B'
        finally:
            session.pointer.button(False)
        wait(lambda: focused_previews(session) == [b['id']], 'Releasing the drag over B did not switch keyboard focus')
        session.keys('h')
        wait(lambda: key_count(second_log, 'h') == 1, 'Hover focus transfer did not route typing into B')
        width, height = hidden[1][2]
        source_click(session, b, 400/width, 46/height)
        popup = wait(lambda: (rows := events(second_log, 'popup-layout')) and rows[-1], 'GTK menu did not open under follow-pointer focus')
        session.move(*a_point)
        assert focused_previews(session) == [b['id']], 'An open app menu lost keyboard focus to a neighboring preview'
        source_click(session, b, (popup['x']+popup['width']/2)/width, (popup['y']+popup['height']/2)/height)
        wait(lambda: events(second_log, 'popup-choice'), 'Menu item did not receive its click under follow-pointer focus')
        session.move(*b_point)
        session.keys('p')
        wait(lambda: key_count(second_log, 'p', 'root-key') == 1, 'Typing after menu selection remained on the dismissed popup')
        session.keys('-M', 'ctrl', '-M', 'alt', '-k', 'Escape', '-m', 'alt', '-m', 'ctrl')
        session.keys('k')
        wait(lambda: key_count(public_log, 'k', 'root-key') == 1 and not focused_previews(session),
             'Explicit release under a stationary pointer did not leave typing in the public app')
        session.move(b_point[0]+1, b_point[1])
        session.keys('i')
        wait(lambda: key_count(public_log, 'i', 'root-key') == 1, 'Hover focus reacquired B after explicit release without leaving')
        session.move(*a_point)
        wait(lambda: focused_previews(session) == [a['id']], 'Re-entering A did not resume hover focus')
        cross_with_chord(session, b_point, first_log, second_log, [a['id']], [b['id']])
        cross_with_chord(session, outside, second_log, public_log, [b['id']], [])
        session.keys('j')
        wait(lambda: key_count(public_log, 'j', 'root-key') == 1 and not focused_previews(session), 'Leaving all previews retained typing')
        assert key_count(first_log, 'j') == key_count(second_log, 'i') == 0
        assert key_count(second_log, 'k') == 0
        cross_with_chord(session, a_point, public_log, first_log, [], [a['id']])
        no_warps = h.call('repl', 'return hl.get_config("cursor.no_warps")')
        assert no_warps in ('true', 'false'), no_warps
        try:
            h.eval('hl.config({cursor={no_warps=true}})')
            held_position = h.read('cursorpos')
            h.dispatch('focus', window='address:'+public)
            wait(lambda: not focused_previews(session), 'An explicit compositor focus change retained the hidden keyboard target')
            assert h.read('cursorpos') == held_position, 'Selecting a public window warped the pointer out of the preview'
            session.move(a_point[0]+1, a_point[1])
            session.keys('q')
            wait(lambda: key_count(public_log, 'q', 'root-key') == 1, 'A minor motion stole focus back from the selected public window')
        finally:
            h.eval('hl.config({cursor={no_warps='+no_warps+'}})')
        session.move(*outside)
        configure('floatingPreviewKeyboardFocus', 'click')
        print('PASS follow-pointer keyboard ownership, held-drag protection, explicit release and ordinary focus recovery', flush=True)

        configure('grouping', 'app')
        a_presses, b_presses = count(first_log, 'press'), count(second_log, 'press')
        expand(session)
        assert count(first_log, 'press') == a_presses and count(second_log, 'press') == b_presses, \
            'The group-cover click reached one of its apps'
        wait(lambda: scene_ready((a, b)), 'Expanded exact windows did not register for input')
        click_source(session, b)
        session.keys('f')
        wait(lambda: key_count(second_log, 'f') == 1, 'Typing into the selected group tile did not reach B')
        wait(lambda: focused_previews(session) == [b['id']], 'The group did not identify the exact tile receiving keys')
        assert count(first_log, 'press') == a_presses and key_count(first_log, 'f') == 0
        assert count(second_log, 'press') == b_presses+1
        close_expansion(session)
        configure('grouping', 'window')
        a_point = center(session, a)
        print('PASS one group-cover click expands and exact tile clicks and keys reach only their selected window', flush=True)

        configure('floatingPreviewInteraction', 'off')
        configure('floatingPreviewActivation', 'ignore')
        wait(lambda: not shell('status')['previewDrops']['status'].get('sceneOwner'), 'Disabling input retained the native scene')
        old = count(first_log, 'press')
        click(session, a_point)
        assert count(first_log, 'press') == old
        assert_source(a, hidden[0])
        value = wait(lambda: (value := card(session, a)) and value['interaction']['controlsVisible'] and value,
                     'Passive ignore hid explicit Restore')
        session.click(value['interaction']['restoreRect'])
        wait(lambda: source_geometry(first) == original[0], 'Explicit Restore did not recover A’s original geometry')
        command('restore', b['id'], '--to', 'original')
        wait(lambda: source_geometry(second) == original[1], 'B did not retain its original geometry on restore')
        assert not command('list')['windows']
        print('PASS disabled input, passive ignore and explicit full-window restoration', flush=True)


if __name__ == '__main__':
    main()
