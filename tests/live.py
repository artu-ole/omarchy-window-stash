#!/usr/bin/env python3
"""Live tests use disposable windows. Run from an unlocked Hyprland session."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'controller'))
from stash import Hyprland
from pointer import Pointer
from desktop_test import desktop_test

h=Hyprland()
binary=str(Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'omarchy/plugins/community.window-stash/window-stash')
processes=[]
addresses=[]
original=None
origin_ws=None


def wait(predicate, message, timeout=8):
    end=time.monotonic()+timeout
    last_shell_error=None
    while time.monotonic()<end:
        try:
            value=predicate()
        except subprocess.CalledProcessError as error:
            args=error.cmd
            command=list(args[1:]) if isinstance(args,(tuple,list)) else []
            status_poll=((len(command)>=2 and command[1]=='status')
                         or (len(command)>=4 and command[:2]==['shell','call'] and command[3]=='status'))
            if not command or Path(str(args[0])).name!='omarchy-shell' or not status_poll:
                raise
            # A shell restart briefly removes IPC targets. Retry status reads
            # within the existing deadline; mutations and other tools fail fast.
            last_shell_error=str(error.stderr or error.output or error).strip()
            value=None
        if value:return value
        time.sleep(.08)
    raise AssertionError(message+(f'; last shell status error: {last_shell_error}' if last_shell_error else ''))


def command(*args):
    result=subprocess.run([sys.executable,binary,*map(str,args)],capture_output=True,text=True)
    data=json.loads(result.stdout)
    assert result.returncode==0,data
    return data


def shell(method,*args):
    text=subprocess.check_output(['omarchy-shell','window-stash',method,*args],text=True)
    return json.loads(text) if text.strip() else None


def configure(key,value):
    shell('configure',key,str(value))
    wait(lambda:shell('status')['settings'].get(key)==value,'Setting did not update: '+key)


def fixture_settings():
    """Use deterministic legacy fixture geometry, motion and visible chrome.

    Call inside a suite's preserving try/finally, after saving its preferences.
    Domain-specific settings can then be exercised without inheriting unrelated
    preferences from another suite or an interactive session.
    """
    values=dict(sizePreset='100',animationSpeed='normal',hoverPreview='off',
                animations='full',dockOpacity=100,iconOpacity=100,
                iconFrame='shown',dockFrame='shown',dragMotion='direct',
                floatingPlacement='free',floatingAnimation='arc',
                floatingDirection='vertical',iconShape='auto',dockCorners='theme',
                dockCornerRadius=12,scope='global',restoreDestination='current',
                grouping='window',presentation='dock',dockSide='bottom',staticDockLock='locked')
    current=shell('status')['settings']
    for key,value in values.items():
        if current.get(key)!=value:configure(key,value)


def require_empty_stash(snapshot):
    """Refuse unsafe legacy fixtures before their destructive cleanup is armed."""
    if snapshot['windows']:
        raise RuntimeError('Run this legacy suite in an isolated desktop with an empty stash; '
                           'existing stashed windows were left untouched')


def fixture_environment(xwayland=False):
    env=dict(os.environ,GDK_BACKEND='x11' if xwayland else 'wayland')
    if xwayland:
        # Nested compositors inherit their parent's DISPLAY. XWayland clients
        # must connect to the compositor under test, with its own authority.
        display=h.call('repl',"return os.getenv('DISPLAY') or '__window_stash_unset__'")
        assert display.startswith(':') and display[1:].split('.',1)[0].isdigit(), \
            'The compositor under test has no XWayland display'
        env['DISPLAY']=display
        authority=h.call('repl',"return os.getenv('XAUTHORITY') or '__window_stash_unset__'")
        if authority=='__window_stash_unset__':env.pop('XAUTHORITY',None)
        else:env['XAUTHORITY']=authority
    return env


def spawn(title,xwayland=False):
    env=fixture_environment(xwayland)
    log=open('/tmp/window-stash-test-windows.log','a')
    p=subprocess.Popen(['/usr/bin/python3',str(ROOT/'tests/test-window.py'),title],env=env,
                       stdout=log,stderr=log,start_new_session=True)
    processes.append(p)
    c=wait(lambda:next((c for c in h.read('clients') if c['title']==title),None),'Window did not open: '+title)
    addresses.append(c['address'])
    assert c['xwayland']==xwayland,c
    h.dispatch('window.move',window='address:'+c['address'],workspace='9',follow=True)
    return c['address']


def stash(address):
    ident=command('minimize','--address',address)['id']
    wait(lambda:any(w['id']==ident for w in command('list')['windows']),'Stash not recorded')
    wait(lambda:shell('status')['windows']==len(command('list')['windows']),'UI did not update')
    return ident


def monitor_point(monitor,x,y):
    """Map a surface-local logical point to the virtual pointer desktop."""
    monitors=h.read('monitors')
    current=next(value for value in monitors if value['name']==monitor['name'])
    left=min(value['x'] for value in monitors);top=min(value['y'] for value in monitors)
    right=max(value['x']+round(value['width']/value['scale']) for value in monitors)
    bottom=max(value['y']+round(value['height']/value['scale']) for value in monitors)
    return current['x']+x-left,current['y']+y-top,right-left,bottom-top


def main():
    global original,origin_ws
    original=h.read('activewindow');origin_ws=h.read('activeworkspace')['id']
    assert not command('list')['windows'],'Restore your stash before running live tests'
    fixture_settings()
    configure('minimizeShortcut','SUPER + D')
    configure('restoreLastShortcut','SUPER + Z')
    wait(lambda:all(shell('status')['activeShortcuts'].get(key)==value for key,value in
                   {'minimizeShortcut':'SUPER + D','restoreLastShortcut':'SUPER + Z'}.items()),
         'Live fixture shortcuts did not register')
    shell('dismiss')
    native=spawn('Window Stash native test')
    target='address:'+native
    h.dispatch('window.float',window=target,action='on')
    m=next(m for m in h.read('monitors') if m['focused'])
    h.dispatch('window.resize',window=target,x=640,y=420,relative=False)
    h.dispatch('window.move',window=target,x=m['x']+120,y=m['y']+160,relative=False)
    time.sleep(.2)
    before=h.client(native)
    ident=stash(native)
    command('restore',ident,'--to','current','--workspace',9)
    after=h.client(native)
    assert after['floating'] and before['size']==after['size'] and before['at']==after['at'],(before,after)
    print('PASS native floating geometry',flush=True)

    # Fully exercise ordinary maximized and fullscreen state restoration.
    for state in (1,2):
        h.dispatch('window.fullscreen_state',window=target,internal=state,client=state,action='set')
        before_state=h.client(native)['fullscreen']
        assert before_state==state,(before_state,state)
        ident=stash(native)
        command('restore',ident,'--to','current','--workspace',9)
        assert h.client(native)['fullscreen']==state,h.client(native)
        h.dispatch('window.fullscreen_state',window=target,internal=0,client=0,action='set')
    print('PASS maximized and fullscreen restoration',flush=True)

    # XWayland uses the same controller and state, without a separate code path.
    x11=spawn('Window Stash XWayland test',True)
    ident=stash(x11)
    command('restore',ident,'--to','current','--workspace',9)
    assert h.client(x11)['workspace'].get('id')==9
    print('PASS XWayland minimize/restore',flush=True)

    h.dispatch('window.close',window='address:'+x11)
    x11=spawn('Window Stash second native test')
    m=next(monitor for monitor in h.read('monitors') if monitor['focused'])
    def surface():return next(value for value in shell('status')['surfaces'] if value['screen']==m['name'])

    # Both application windows must group together; per-window mode must not.
    first=stash(native);second=stash(x11)
    configure('grouping','app')
    wait(lambda:surface()['groups']==1,'App grouping failed')
    configure('grouping','window')
    wait(lambda:surface()['groups']==2,'Window grouping failed')
    print('PASS grouping',flush=True)

    configure('presentation','bubbles')
    status=wait(lambda:surface() if len(surface()['bubbles'])==2 else None,'Bubbles did not appear')
    pointer=Pointer()
    try:
        bubble=status['bubbles'][0]
        x,y=bubble['x']+bubble['width']/2,bubble['y']+bubble['height']/2
        pointer.move(*monitor_point(m,x,y));pointer.button(True)
        for step in range(1,6):
            pointer.move(*monitor_point(m,x-20*step,y+12*step));time.sleep(.03)
        pointer.button(False)
        wait(lambda:bool(command('list')['positions']),'Bubble position not saved')
        assert len(command('list')['windows'])==2,'Dragging restored a window'
        position=next(value for value in surface()['bubbles'] if value['key']==bubble['key'])
        assert abs(position['x']-bubble['x'])>30,(position,bubble)
        configure('presentation','dock')
        configure('presentation','bubbles')
        wait(lambda:any(b['key']==bubble['key'] and abs(b['x']-position['x'])<3 for b in surface()['bubbles']),'Bubble position was not retained')
        print('PASS bubble drag and position persistence',flush=True)

        configure('presentation','dock')
        status=wait(lambda:surface() if surface()['eligible']==2 and surface()['shelf']['icons'] else None,'Dock missing')
        shelf=status['shelf']
        # The first icon is the most recently minimized window.
        icon=shelf['icons'][0]
        pointer.click(*monitor_point(m,icon['x']+icon['width']/2,icon['y']+icon['height']/2))
        wait(lambda:len(command('list')['windows'])==1,'Dock click did not restore')
        print('PASS dock click restoration',flush=True)
    finally:pointer.close()

    command('restore-all','--to','current','--workspace',9)
    # Original destination must differ from the invoking current workspace.
    ident=stash(native)
    h.dispatch('focus',workspace='10')
    command('restore',ident,'--to','original')
    assert h.client(native)['workspace'].get('id')==9
    ident=stash(native)
    h.dispatch('focus',workspace='10')
    configure('scope','workspace')
    assert command('restore-last')['action']=='noop'
    shell('all')
    wait(lambda:shell('status')['dialog']=='picker','Global recovery picker missing')
    shell('dismiss')
    configure('scope','global')
    command('restore-last')
    assert h.client(native)['workspace'].get('id')==10
    print('PASS original/current destinations and workspace scope',flush=True)

    # Actual keybindings: restore and stash through the compositor keyboard path.
    h.dispatch('focus',window=target)
    # wtype creates its own keymap; physical-code matching intentionally does
    # not match it. Change matching for this test only, never the installation.
    matching=h.call('repl','return hl.get_config("input.resolve_binds_by_sym")')
    try:
        h.eval('hl.config({input={resolve_binds_by_sym=true}})')
        subprocess.run(['wtype','-M','logo','-s','60','-k','d','-s','60','-m','logo'],check=True)
        wait(lambda:h.client(native)['workspace']['name']=='special:window-stash','Super+D did not minimize')
        subprocess.run(['wtype','-M','logo','-s','60','-k','z','-s','60','-m','logo'],check=True)
        wait(lambda:h.client(native)['workspace'].get('id')==10,'Super+Z did not restore')
    finally:h.eval('hl.config({input={resolve_binds_by_sym='+matching+'}})')
    print('PASS Super+D / Super+Z through virtual-keyboard keysym matching',flush=True)

    ident=stash(native)
    subprocess.run(['omarchy','restart','shell'],check=True,timeout=30)
    wait(lambda:shell('status')['windows']==1,'Stash did not survive shell restart')
    command('restore',ident,'--to','current','--workspace',10)
    assert h.client(native)['floating']
    print('PASS shell restart recovery',flush=True)


@desktop_test('Window Stash live tests')
def run():
    snapshot=command('list');settings=snapshot['settings']
    require_empty_stash(snapshot)
    try:main()
    finally:
        subprocess.run([binary,'restore-all','--to','current'],capture_output=True)
        for address in addresses:
            if h.client(address):h.dispatch('window.close',window='address:'+address)
        for p in processes:
            if p.poll() is None:p.terminate()
        for key,value in settings.items():
            try:configure(key,value)
            except Exception:pass
        shell('dismiss')
        if origin_ws:h.dispatch('focus',workspace=str(origin_ws))
        if original and h.client(original['address']):h.dispatch('focus',window='address:'+original['address'])


if __name__=='__main__':run()
