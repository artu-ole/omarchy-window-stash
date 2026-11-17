"""Helpers for an actual disposable Flea GUI; no actions at import time."""
import os
from pathlib import Path
import subprocess


def ipc(pid, method, *arguments):
    result = subprocess.run(['flea', 'ipc', '--pid', str(pid), 'call', 'flea', method,
                             *map(str, arguments)], capture_output=True, text=True, timeout=6)
    if result.returncode:
        raise RuntimeError((method, result.returncode, result.stdout, result.stderr))
    return result.stdout.strip()


def row_point(pid, name):
    """Read exact source-local coordinates, refusing missing/unlaid-out rows."""
    total = int(ipc(pid, 'total'))
    for index in range(total):
        if ipc(pid, 'visibleRowName', index) == name:
            fields = ipc(pid, 'rowCentre', index).split()
            if len(fields) != 2:
                raise RuntimeError(('rowCentre unavailable', name, fields))
            point = tuple(map(float, fields))
            if min(point) <= 0:
                raise RuntimeError(('rowCentre not laid out', name, point))
            return point
    raise RuntimeError(('Flea row not present', name, total))


def preview_point(hypr, card, address, point):
    """Return monitor-local preview coordinates for a source client point."""
    image = card['imageRect']
    size = hypr.client(address)['size']
    return (image['x']+image['width']*point[0]/size[0],
            image['y']+image['height']*point[1]/size[1])


def spawn(session, folder, stderr, hypr, wait):
    """Only call inside the root's notified isolated desktop test."""
    assert os.environ.get('WINDOW_STASH_ISOLATED_TEST') == '1' and (Path.home()/'.window-stash-isolated').is_file(), \
        'Refusing Flea launch outside an explicitly disposable compositor'
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder/'aaa').mkdir(exist_ok=True)
    for name in ('inside.txt', 'outbound.txt'):
        (folder/name).write_text('Window Stash disposable drag payload: '+name+'\n')
    known = {window['address'] for window in hypr.read('clients')}
    with Path(stderr).open('w') as log:
        process = subprocess.Popen(['flea', '--gui', str(folder)], env=dict(os.environ), stdout=log, stderr=log)
    session.processes.append(process)
    try:
        client = wait(lambda: next((window for window in hypr.read('clients')
            if window['address'] not in known and window.get('class') == 'com.thisisgm.flea'), None),
            'Actual disposable Flea GUI did not map', timeout=30)
    except Exception:
        print('Flea launch diagnostics:',process.poll(),Path(stderr).read_text(errors='replace')[-4000:],flush=True)
        raise
    session.addresses.append(client['address'])
    pid = client['pid']
    def ready():
        try:
            return ipc(pid, 'ready') == 'true' and ipc(pid, 'path') == str(folder)
        except (RuntimeError, subprocess.TimeoutExpired):
            return False
    wait(ready, 'Flea GUI did not reach fixture folder', timeout=30)
    hypr.dispatch('window.float', window='address:'+client['address'], action='on')
    hypr.dispatch('window.resize', window='address:'+client['address'], x=1000, y=700, relative=False)
    return client['address'], pid
