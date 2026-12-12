#!/usr/bin/env python3
"""Offline, physical-pointer Brave DND proof for a disposable compositor only.

Helpers are reusable by the combined Flea/Brave probe. No upload handler exists;
file drops inspect only disposable local DataTransfer payloads in memory.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
from urllib.parse import unquote

from live import command, configure, h, shell, wait
from bridge import BridgeManager
from desktop_test import desktop_test
from floating_preview_aspect import pause_captures
from floating_previews import card, park, seed
from interactive_apps import spawn
from interactive_previews import active, start, stopped
from native_session import NativeSession
from preview import API, PreviewBridge
from stash import SPECIAL


def require_private():
    assert os.environ.get('WINDOW_STASH_ISOLATED_TEST') == '1' and (Path.home()/'.window-stash-isolated').is_file(), \
        'Refusing DND automation outside a disposable compositor'
    runtime=Path(os.environ['XDG_RUNTIME_DIR'])
    metadata=runtime.stat()
    assert runtime.is_dir() and metadata.st_uid==os.getuid() and metadata.st_mode & 0o077==0, \
        'The disposable runtime must be an owner-only directory for Flea IPC'


def require_drag_bridge():
    require_private()
    PreviewBridge(h).ensure()
    manager=BridgeManager(h)
    native=manager.native()
    assert native.get('fingerprint')==manager.build(manager.commit())['fingerprint'], \
        'File drag tests require the current native build'
    assert h.call('repl','return '+API+'.status().capabilities.dragDrop==true')=='true', \
        'File drag tests require native drag-and-drop support'


def assert_stashed(record):
    client=h.client(record['address'])
    assert client and client['workspace']['name']==SPECIAL, 'File drag restored a preview source'
    assert client['pid']==record['pid'] and client['stableId']==record['stableId'] and record['tag'] in client['tags'], \
        'File drag changed the exact owned preview source'


def assert_drop_coordinates(state):
    drops=[event for event in state['events'] if event['type']=='drop']
    assert drops, 'The browser did not record an actual drop event'
    drop=drops[-1];target=state['target']
    assert abs(drop['x']-target['cx'])<=3 and abs(drop['y']-target['cy'])<=3, \
        ('Drop coordinates did not map to the miniature target center',drop,target)


def configure_preview():
    for key, value in dict(presentation='previews', scope='workspace', grouping='window', restoreDestination='original',
                           floatingPreviewInteraction='on', floatingPreviewActivation='explicit', floatingPreviewKeyboard='click',
                           floatingPreviewInteractionFps='60', floatingPreviewControls='always', floatingPreviewUpdate='live',
                           livePreviewCompatibility='enhanced', hoverPreview='off', floatingPreviewSizing='free',
                           floatingPreviewTitles='hidden', floatingPreviewFrame='hidden', floatingPreviewLock='unlocked',
                           floatingPreviewInteractionResize='off', floatingPlacement='free', dragMotion='direct',
                           animations='off', iconOpacity=100).items():
        configure(key, value)


def drag(session, first, last, *, steps=24, dwell=.25):
    """Physical virtual-pointer drag between output-local logical coordinates."""
    session.move(first[0]-1, first[1]);session.move(*first)
    session.pointer.button(True, 272)
    try:
        time.sleep(dwell)
        for index in range(1, steps+1):
            ratio=index/steps
            session.move(first[0]+(last[0]-first[0])*ratio, first[1]+(last[1]-first[1])*ratio)
            time.sleep(.035)
        time.sleep(.45)
    finally:
        session.pointer.button(False, 272)
    time.sleep(.6)


class BraveProbe:
    def __init__(self, session, directory):
        require_private()
        self.session=session
        self.directory=Path(directory)
        self.title='Window Stash offline DND '+uuid.uuid4().hex[:8]
        self.log=self.directory/'brave.stderr'
        self.record=None
        self.page=self.directory/'brave-dnd.html'
        self.page.write_text('''<!doctype html><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;background:#14283c;color:#fff;font:20px sans-serif;overflow:hidden}
#source{position:absolute;left:7%;top:12%;width:23%;height:24%;background:#e4a64b;color:#101010;padding:18px;border-radius:8px;user-select:none}
#drop{position:absolute;left:48%;top:8%;width:44%;height:60%;background:#244c42;border:4px dashed #7ad9ad;padding:24px;border-radius:8px}
#file{position:absolute;left:7%;top:78%;width:35%;height:12%;background:#eee;color:#000}
#summary{position:absolute;left:48%;top:74%;width:45%;height:18%;font-size:15px;white-space:pre-wrap}
</style><div id="source" draggable="true">Drag this tile</div><div id="drop">Drop text or local files here</div>
<input type="file" id="file" multiple><div id="summary"></div><script>
const title=__TITLE__;
document.title=title;
const state={ready:true,dragstarts:0,dragenters:0,dragovers:0,drops:0,dragends:0,lastText:'',lastFiles:[],lastTypes:[],lastContents:[],inputFiles:[],events:[]};
function rect(id){const r=document.getElementById(id).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,cx:r.x+r.width/2,cy:r.y+r.height/2};}
function publish(){state.width=innerWidth;state.height=innerHeight;state.source=rect('source');state.target=rect('drop');state.file=rect('file');
 document.getElementById('summary').textContent=JSON.stringify({drops:state.drops,text:state.lastText,files:state.lastFiles},null,2);
 console.info(title+'|'+encodeURIComponent(JSON.stringify(state)));}
function record(event){state.events.push({type:event.type,x:event.clientX,y:event.clientY,types:event.dataTransfer?Array.from(event.dataTransfer.types):[]});if(state.events.length>14)state.events.shift();}
const source=document.getElementById('source'),target=document.getElementById('drop');
source.addEventListener('dragstart',event=>{event.dataTransfer.effectAllowed='copy';event.dataTransfer.setData('text/plain','window-stash-dnd-token');state.dragstarts++;record(event);publish();});
source.addEventListener('dragend',event=>{state.dragends++;record(event);publish();});
target.addEventListener('dragenter',event=>{event.preventDefault();state.dragenters++;record(event);publish();});
target.addEventListener('dragover',event=>{event.preventDefault();event.dataTransfer.dropEffect='copy';state.dragovers++;if(state.dragovers%5===1){record(event);publish();}});
target.addEventListener('drop',event=>{event.preventDefault();state.drops++;state.lastText=event.dataTransfer.getData('text/plain');state.lastTypes=Array.from(event.dataTransfer.types);state.lastFiles=Array.from(event.dataTransfer.files).map(file=>({name:file.name,size:file.size,type:file.type}));state.lastContents=[];state.readError='';const files=Array.from(event.dataTransfer.files),revision=state.drops;Promise.all(files.map(async file=>({name:file.name,text:await file.text()}))).then(value=>{if(state.drops===revision){state.lastContents=value;publish()}}).catch(error=>{if(state.drops===revision){state.readError=String(error);publish()}});record(event);publish();});
document.getElementById('file').addEventListener('change',event=>{state.inputFiles=Array.from(event.target.files).map(file=>({name:file.name,size:file.size}));publish();});
addEventListener('resize',publish);publish();
</script>'''.replace('__TITLE__',json.dumps(self.title)))
        argv=['brave','--user-data-dir='+str(self.directory/'brave-profile'),'--no-first-run','--no-default-browser-check','--enable-logging=stderr',
              '--disable-background-networking','--disable-component-update','--disable-sync','--disable-features=MediaRouter',
              '--password-store=basic','--ozone-platform=wayland','--no-sandbox','--app='+self.page.as_uri(),
              '--class=org.windowstash.DragDropBrave']
        self.address=spawn(session,argv,self.title,self.log)
        h.dispatch('window.move',window='address:'+self.address,x=session.monitor['x']+100,y=session.monitor['y']+100,relative=False)
        wait(lambda:(value:=self.state()) and value['width']>500,'Offline Brave DND page did not become ready',timeout=30)
        time.sleep(.4)

    def state(self):
        # Hyprland limits reported window titles to 512 characters. Keep the
        # complete DOM/file observations in the disposable browser's stderr.
        marker = self.title + '|'
        for line in reversed(self.log.read_text(errors='replace').splitlines()):
            _, found, payload = line.partition(marker)
            if found:
                try:
                    return json.JSONDecoder().raw_decode(unquote(payload))[0]
                except ValueError:
                    continue
        return None

    def point(self,name,*,preview=None):
        """Map DOM rectangle center through actual client chrome and preview size."""
        use_preview=self.record is not None if preview is None else preview
        state=self.state()
        assert state and name in state,(name,state)
        client=h.client(self.address)
        inset_x=max(0,(client['size'][0]-state['width'])/2)
        inset_y=max(0,client['size'][1]-state['height'])
        px,py=inset_x+state[name]['cx'],inset_y+state[name]['cy']
        if use_preview:
            image=card(self.session,self.record)['imageRect']
            return image['x']+image['width']*px/client['size'][0],image['y']+image['height']*py/client['size'][1]
        return client['at'][0]-self.session.monitor['x']+px,client['at'][1]-self.session.monitor['y']+py

    def snapshot(self):
        state=self.state()
        native=BridgeManager(h).native()
        client=h.client(self.address)
        return dict(page=state,sourceWorkspace=client['workspace'] if client else None,
                    interactionActive=bool(self.record and active(self.record)),
                    native={name:native.get(name) for name in ('inputActive','heldButtons','heldKeys','pendingButtons','pendingKeys','owners','windows')})

    def baseline(self):
        before=self.state()
        drag(self.session,self.point('source',preview=False),self.point('target',preview=False))
        after=wait(lambda:(value:=self.state()) and value['drops']>before['drops'] and value,
                   'Visible Brave baseline did not receive the real HTML5 drop')
        assert after['lastText']=='window-stash-dnd-token',after
        print('PASS visible Brave baseline HTML5 drag/drop',json.dumps(after),flush=True)
        return after

    def stash(self,*,x=180,y=160,width=600,activate=True):
        self.record=park(self.session,self.address)
        seed(self.session,self.record,x,y,width)
        if activate:
            start(self.session,self.record)
            wait(lambda:active(self.record),'Brave preview input did not activate')
        return self.record

    def within_preview(self):
        before=self.state()
        first,last=self.point('source'),self.point('target')
        print('Brave preview drag points',json.dumps(dict(first=first,last=last)),flush=True)
        drag(self.session,first,last)
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            value=self.state()
            if value and value['drops']>before['drops']:break
            time.sleep(.1)
        result=self.snapshot()
        result['previewDropReceived']=bool(result['page'] and result['page']['drops']>before['drops'])
        result['beforeCounters']={key:before[key] for key in ('dragstarts','dragovers','drops','dragends')}
        print('BRAVE_PREVIEW_DND_RESULT',json.dumps(result),flush=True)
        assert result['previewDropReceived'],'Interactive Brave did not receive the actual HTML5 drop'
        assert result['interactionActive'], 'Completed HTML5 drop ended the Brave preview interaction'
        assert result['page']['lastText']=='window-stash-dnd-token',result
        assert_drop_coordinates(result['page'])
        assert_stashed(self.record)
        return result

    def drop_point(self):
        return self.point('target')

    def wait_file_drop(self,before=0,seconds=4):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            value=self.state()
            if value and value['drops']>before and value['lastFiles']:return value
            time.sleep(.1)
        return self.state()


@desktop_test('Isolated actual Brave drag-and-drop probe')
def main():
    require_private()
    assert not command('list')['windows'],'Use an empty disposable stash'
    require_drag_bridge()
    with tempfile.TemporaryDirectory(prefix='brave-dnd-') as temporary,NativeSession() as session:
        try:
            configure_preview()
            session.spawn(app='org.windowstash.BraveDNDWitness')
            probe=BraveProbe(session,Path(temporary))
            probe.baseline()
            probe.stash()
            probe.within_preview()
        finally:
            pause_captures(session)
    assert stopped() and not command('list')['windows']


if __name__=='__main__':main()
