"""Actual Flea-to-Brave file drops in public/preview combinations.

Only disposable files, an offline page, a private home/compositor and physical
virtual-pointer input are used. --multi selects two files using real clicks.
"""
import argparse
import json
from pathlib import Path
import os
import subprocess
import tempfile
import time
from live import ROOT, command, configure, h, shell, wait
from bridge import BridgeManager
from desktop_test import desktop_test
from floating_preview_aspect import pause_captures
from floating_previews import card, park, seed
from interactive_previews import active, start, stopped
from native_session import NativeSession
from drag_drop_browser import (BraveProbe, assert_drop_coordinates, assert_stashed,
                               configure_preview, drag, require_drag_bridge, require_private)
from flea_drag import ipc, row_point, preview_point, spawn


def state(address):
    value=h.client(address)
    return None if not value else {key:value.get(key) for key in ('workspace','at','size','mapped')}


def set_geometry(session,address,x,y,width,height):
    h.dispatch('window.float',window='address:'+address,action='on')
    h.dispatch('window.resize',window='address:'+address,x=width,y=height,relative=False)
    h.dispatch('window.move',window='address:'+address,
               x=session.monitor['x']+x,y=session.monitor['y']+y,relative=False)
    time.sleep(.3)


def public_point(session,address,point):
    client=h.client(address)
    return (client['at'][0]-session.monitor['x']+point[0],
            client['at'][1]-session.monitor['y']+point[1])


def file_point(session,address,pid,name,record=None):
    point=row_point(pid,name)
    return preview_point(h,card(session,record),address,point) if record else public_point(session,address,point)


def click_point(session,point):
    session.move(point[0]-1,point[1]);session.move(*point)
    session.pointer.click(*session.point(*point))
    time.sleep(.18)


def selected_names(pid):
    raw=ipc(pid,'selectedIndices')
    indices=[int(value) for value in raw.replace(' ','').split(',') if value]
    return sorted(ipc(pid,'visibleRowName',index) for index in indices)


def select_payload(session,address,pid,names,record=None):
    """Physical clicks select only the requested files; IPC merely observes."""
    if len(names)==1:
        return None
    assert len(names)==2
    click_point(session,file_point(session,address,pid,names[0],record))
    wait(lambda:int(ipc(pid,'selectionCount'))==1,'Flea first physical click did not select one file')
    held=subprocess.Popen(['wtype','-s','100','-P','Control_L','-M','ctrl',
                           '-s','900','-m','ctrl','-p','Control_L','-s','100'],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        time.sleep(.3)
        click_point(session,file_point(session,address,pid,names[1],record))
    finally:
        held.wait(timeout=4)
    wait(lambda:int(ipc(pid,'selectionCount'))==2 and selected_names(pid)==sorted(names),
         'Flea physical Ctrl-click did not select the two exact disposable files')
    return dict(count=int(ipc(pid,'selectionCount')),names=selected_names(pid))


def probe(source_preview,target_preview,index,*,multi=False,mouse_only=False,active_target=False,always=False):
    case=('preview' if source_preview else 'public')+'-to-'+('preview' if target_preview else 'public')
    result={'case':case,'sourcePreview':source_preview,'targetPreview':target_preview,
            'multi':multi,'mouseOnly':mouse_only,'always':always,'targetInitiallyActivated':target_preview and active_target}
    with tempfile.TemporaryDirectory(prefix='flea-brave-dnd-'+str(index)+'-') as temporary, NativeSession() as session:
        directory=Path(temporary)
        try:
            configure_preview()
            if always:
                configure('floatingPreviewInteraction','always')
            configure('floatingPreviewKeyboard','mouse' if mouse_only else 'click')
            session.spawn(app='org.windowstash.FleaBraveDNDWitness')
            folder=directory/'Flea drag folder'
            flea_address,pid=spawn(session,folder,directory/'flea.stderr',h,wait)
            browser_dir=directory/'browser';browser_dir.mkdir()
            browser=BraveProbe(session,browser_dir)
            set_geometry(session,flea_address,40,80,850,700)
            set_geometry(session,browser.address,1000,80,850,700)
            wait(lambda:ipc(pid,'listInFlight')=='false','Flea listing did not settle')
            names=['inside.txt','outbound.txt'] if multi else ['outbound.txt']
            originals={name:(folder/name).read_bytes() for name in names}
            # Mouse-only preview mode deliberately cannot send keyboard modifiers
            # to a hidden source. Select publicly first, then preserve that exact
            # selection while stashing; the drag still happens through the preview.
            if multi and (not source_preview or mouse_only):
                result['selection']=select_payload(session,flea_address,pid,names)
            source_record=None
            if source_preview:
                source_record=park(session,flea_address)
                seed(session,source_record,40,100,650)
            if target_preview:
                if active_target:
                    browser.stash(x=1000,y=100,width=800)
                else:
                    browser.stash(x=1000,y=100,width=800,activate=False)
            if always and (source_record or browser.record):
                wanted={r['id'] for r in (source_record,browser.record) if r}
                def scene_ready():
                    drops=shell('status')['previewDrops']
                    return (drops['status'].get('sceneOwner') and not drops['error']
                            and wanted <= {t['id'] for t in drops['targets'] if t['eligible']}
                            and drops['status'].get('count',0)>=len(wanted))
                wait(scene_ready,'Always scene did not register the test previews')
            if source_preview:
                if not always:
                    start(session,source_record)
                if multi and not mouse_only:
                    result['selection']=select_payload(session,flea_address,pid,names,source_record)
                if multi:
                    assert int(ipc(pid,'selectionCount'))==2 and selected_names(pid)==sorted(names)
            first=file_point(session,flea_address,pid,'outbound.txt',source_record)
            last=browser.point('target',preview=target_preview)
            before=browser.state()
            result.update(first=first,last=last,beforeDrops=before['drops'],expectedNames=sorted(names),
                          sourceBefore=state(flea_address),targetBefore=state(browser.address),
                          targetInteractionBefore=bool(browser.record and active(browser.record)))
            if target_preview and not active_target:
                assert not result['targetInteractionBefore'],'Passive destination unexpectedly acquired input'
            print('CROSS_APP_START',json.dumps(result),flush=True)
            drag(session,first,last,steps=36,dwell=.35)
            received=browser.wait_file_drop(before['drops'],seconds=4)
            if received and received['drops']>before['drops']:
                received=wait(lambda:(value:=browser.state()) and len(value.get('lastContents',[]))==len(names) and value,'Browser file content was not readable')
                assert {item['name']:item['text'].encode() for item in received['lastContents']}==originals,received

            try:drag_state=ipc(pid,'dragState')
            except Exception as error:drag_state=str(error)
            received_names=sorted(item['name'] for item in received.get('lastFiles',[])) if received else []
            received_sizes={item['name']:item['size'] for item in received.get('lastFiles',[])} if received else {}
            expected_sizes={name:len(value) for name,value in originals.items()}
            result.update(received=bool(received and received['drops']>before['drops'] and received_names==sorted(names)
                                       and received_sizes==expected_sizes),
                          expectedSizes=expected_sizes,receivedSizes=received_sizes,
                          receivedNames=received_names,browserState=received,fleaDragState=drag_state,
                          sourceAfter=state(flea_address),targetAfter=state(browser.address),
                          sourceFileIntact=all((folder/name).is_file() and (folder/name).read_bytes()==original
                                              for name,original in originals.items()),
                          interaction=bool(source_record and active(source_record)),
                          targetInteractionAfter=bool(browser.record and active(browser.record)),
                          native=BridgeManager(h).native())
            print('CROSS_APP_RESULT',json.dumps(result),flush=True)
            assert result['received'],('Actual file drop was not delivered intact',result)
            assert result['sourceFileIntact'],('File drag modified a source file',result)
            assert result['sourceBefore']==result['sourceAfter'], \
                ('File drag changed source geometry or workspace',result['sourceBefore'],result['sourceAfter'])
            assert result['targetBefore']==result['targetAfter'], \
                ('File drag changed target geometry or workspace',result['targetBefore'],result['targetAfter'])
            if source_record and not always:
                assert result['interaction'], 'Completed file drag ended the source preview interaction'
            assert_drop_coordinates(received)
            for record in (source_record,browser.record):
                if record:
                    assert_stashed(record)
            wait(lambda:not BridgeManager(h).native().get('dragActive'),
                 'The native file drag remained active after a completed drop')
        except Exception as error:
            result['probeError']=repr(error)
            print('CROSS_APP_ERROR',json.dumps(result),flush=True)
            raise
        finally:
            session.keys('-k','Escape')
            pause_captures(session)
    return result


@desktop_test('Isolated actual Flea and Brave drag/drop matrix')
def main(multi=False,mouse_only=False,active_target=False,output=None,always=False):
    require_private()
    assert not command('list')['windows']
    require_drag_bridge()
    values=[]
    try:
        for index,(source,target) in enumerate(((False,False),(True,False),(False,True),(True,True))):
            values.append(probe(source,target,index,multi=multi,mouse_only=mouse_only,active_target=active_target,always=always))
            assert stopped() and not command('list')['windows']
    finally:
        if output:
            path=Path(output).expanduser().resolve()
            assert not path.is_relative_to(ROOT.resolve()), 'Keep desktop test artifacts outside the source checkout'
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(values,indent=2)+'\n')
    assert len(values)==4 and all(value['received'] and value['sourceFileIntact'] for value in values), values
    print('FLEA_BRAVE_MATRIX',json.dumps([{'case':item['case'],'received':item['received'],
                                      'receivedNames':item['receivedNames'],
                                      'sourceFileIntact':item['sourceFileIntact']} for item in values]),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--multi',action='store_true',help='Physically select and drop both disposable text files')
    parser.add_argument('--mouse-only',action='store_true',help='Use pointer-only preview input; preselect files publicly')
    parser.add_argument('--always',action='store_true',help='Use Always interactive previews without explicit activation')
    parser.add_argument('--active-target',action='store_true',
                        help='Initially activate the destination; selecting the source may end or replace its input owner')
    parser.add_argument('--output',type=Path,help='Optional result JSON outside the source checkout; default is stdout only')
    args=parser.parse_args()
    if args.always and args.active_target:
        parser.error('--active-target applies only to manual activation')
    main(args.multi,args.mouse_only,args.active_target,args.output,args.always)
