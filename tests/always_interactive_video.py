#!/usr/bin/env python3
"""Verify that the first click in a stashed Brave video controls the player."""
from pathlib import Path
import tempfile

from always_interactive import scene_ready
from desktop_test import desktop_test
from floating_previews import park, seed
from interactive_fullscreen import browser_exit_modes, modes, original, pixel_colors, require_isolated, spawn_video
from interactive_handoff import source_point
from interactive_previews import assert_source
from live import command, configure, h, shell, wait
from native_session import NativeSession


@desktop_test('Isolated always-interactive Brave video playback and fullscreen')
def main():
    require_isolated()
    with tempfile.TemporaryDirectory(prefix='stash-always-video-') as temporary, NativeSession() as session:
        for key, value in dict(presentation='previews', floatingPreviewInteraction='always',
                               floatingPreviewKeyboard='click', floatingPreviewFullscreen='preview', floatingPreviewUpdate='still',
                               floatingPreviewControls='hover', floatingPreviewSizing='free', floatingPreviewLock='unlocked',
                               floatingPreviewTitles='hidden', floatingPreviewFrame='hidden', floatingPlacement='free',
                               dragMotion='direct', animations='off', restoreDestination='original').items():
            configure(key, value)
        address, state = spawn_video(session, Path(temporary), 'brave')
        control, _ = session.spawn(app='org.windowstash.AlwaysVideoWitness')
        record = park(session, address)
        seed(session, record, 160, 180, 400)
        hidden = original(record)
        h.dispatch('focus', window='address:'+control)
        session.move(60, 120)
        wait(lambda: scene_ready((record,)), 'Brave preview failed to register', timeout=150)

        def button(name):
            page = state()
            x, y = page[name]
            width, height = h.client(address)['size']
            source_point(session, record, x+max(0, (width-page['width'])/2), y+max(0, height-page['height']))

        assert not state()['paused']
        button('ordinary')
        wait(lambda: state()['paused'] and state()['clicks'] == 1, 'The first content click did not pause the actual video once')
        button('ordinary')
        wait(lambda: not state()['paused'] and state()['clicks'] == 2, 'The next content click did not resume playback')
        button('button')
        wait(lambda: state()['element'] == 'VIDEO' and modes(address) == (0, 2), 'Brave did not fullscreen its video inside the miniature')
        wait(lambda: pixel_colors(session, record)[0] > .65, 'The live miniature did not show the fullscreen video')
        before = state()['time']
        wait(lambda: state()['time'] > before+.2, 'Contained fullscreen video stopped playing')
        assert_source(record, hidden)
        session.keys('-k', 'Escape')
        wait(lambda: not state()['fullscreen'], 'Plain Escape did not reach the fullscreen video')
        browser_exit_modes(record)
        print('PASS one-click Brave pause/resume, contained fullscreen playback and Escape', flush=True)

        wait(lambda: shell('status')['previewDrops']['status'].get('activeId') == record['id'],
             'Brave input did not remain active after leaving contained fullscreen')
        configure('floatingPreviewFullscreen', 'desktop')
        wait(lambda: (status := shell('status')['previewDrops']['status']).get('sceneOwner')
             and status.get('state') == 'ready' and status.get('activeId') == '',
             'Desktop fullscreen policy did not release and rearm the preview')
        button('button')
        try:
            wait(lambda: (client := h.client(address)) and client['workspace'].get('id') == session.workspace
                 and modes(address) == (2, 2), 'Desktop fullscreen did not restore Brave to its workspace', timeout=15)
        except AssertionError:
            print('Desktop video handoff:', state(), h.client(address), shell('status')['previewDrops'],
                  [(item['id'], item['phase']) for item in command('list')['windows']], flush=True)
            raise
        assert state()['element'] == 'VIDEO'
        assert not any(item['id'] == record['id'] for item in command('list')['windows'])
        print('PASS explicit desktop fullscreen restores the real Brave video and releases its stash entry', flush=True)


if __name__ == '__main__':
    main()
