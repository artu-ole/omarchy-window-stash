"""Drop regions must not grant access to stale or out-of-scope windows."""
import contextlib
import copy
import json
import os
import signal
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'controller'))
from drag import DragBridge, DragKeeper, targets_request
from stash import DEFAULTS, PREFIX, SPECIAL

ID = 'a'*32


def target(**changes):
    return dict(id=ID, monitor='LEFT', viewKey='preview:'+ID, eligible=True, order=3,
                bounds=dict(x=-1800,y=100,width=340,height=240),
                rect=dict(x=-1790,y=110,width=320,height=220), excludeRects=[], **changes)


class StashFixture:
    def __init__(self):
        self.preferences = dict(DEFAULTS, presentation='previews', floatingPreviewInteraction='on')
        self.state = dict(windows=[dict(id=ID,address='0x1234',pid=123,stableId='11',tag=PREFIX+ID,
                                       phase='stashed',origin=dict(id=3))])
        self.clients = [dict(address='0x1234',pid=123,stableId='11',tags=[PREFIX+ID],mapped=True,
                             workspace=dict(name=SPECIAL))]
        self.monitors = [dict(name='LEFT',x=-1920,y=0,width=1920,height=1080,scale=1,
                              dpmsStatus=True,activeWorkspace=dict(id=3))]
        self.hypr = self
    def read_scene(self):
        return self.read('clients'), self.read('monitors')

    def read(self, name):
        return copy.deepcopy(dict(clients=self.clients,monitors=self.monitors,binds=[])[name])
    def settings(self):
        return dict(self.preferences)
    @contextlib.contextmanager
    def locked(self):
        yield


class BridgeFixture:
    def __init__(self):
        self.targets = []
        self.released = []
        self.ensures = 0
    def ensure(self):
        self.ensures += 1
    def update_targets(self, owner, targets, always=None):
        self.always = copy.deepcopy(always)
        self.targets = copy.deepcopy(targets)
        return dict(dragActive=False,targetId='',dropRevision=0,targetRevision=0)
    def release_targets(self, owner):
        self.released.append(owner)


class DropValidationTests(unittest.TestCase):
    def setUp(self):
        self.stash, self.bridge = StashFixture(), BridgeFixture()
        self.keeper = DragKeeper(self.stash,self.bridge)
    def sync(self, value=None, *, always=False):
        return self.keeper.sync(dict(targets=[target() if value is None else value], always=always))
    def test_exact_owned_source_is_bound_without_app_input_or_file_access(self):
        result = self.sync()
        self.assertEqual(result['count'],1)
        self.assertEqual(self.bridge.targets[0]['window'],dict(id=ID,address='0x1234',pid=123,
                                                             stable_id='11',tag=PREFIX+ID))
        self.keeper.close()
        self.assertEqual(self.bridge.released,[self.keeper.owner])
    def test_stale_or_folded_sources_become_blockers(self):
        for change in ('identity','tag','public','folded','phase','mapped'):
            with self.subTest(change=change):
                self.setUp()
                self.sync()
                if change=='identity':self.stash.clients[0]['stableId']='12'
                elif change=='tag':self.stash.clients[0]['tags']=[]
                elif change=='public':self.stash.clients[0]['workspace']['name']='3'
                elif change=='folded':self.stash.state['windows'][0]['previewFolded']=True
                elif change=='phase':self.stash.state['windows'][0]['phase']='restoring'
                else:self.stash.clients[0]['mapped']=False
                self.assertEqual(self.sync()['count'],0)
                self.assertFalse(self.bridge.targets[0]['eligible'])
                self.assertNotIn('window',self.bridge.targets[0])
                self.assertEqual(self.bridge.targets[0]['bounds'],target()['bounds'])
    def test_workspace_scope_does_not_acquire_another_workspaces_source(self):
        self.sync()
        self.stash.preferences['scope']='workspace'
        self.stash.monitors[0]['activeWorkspace']['id']=4
        self.assertEqual(self.sync()['count'],0)
        self.assertFalse(self.bridge.targets[0]['eligible'])
    def test_disabled_modes_and_display_sleep_release_the_scene(self):
        for kind in ('mode','interaction','display'):
            with self.subTest(kind=kind):
                self.setUp();self.sync()
                if kind=='mode':self.stash.preferences['presentation']='dock'
                elif kind=='interaction':self.stash.preferences['floatingPreviewInteraction']='off'
                else:self.stash.monitors[0]['dpmsStatus']=False
                self.assertEqual(self.sync()['state'],'idle')
                self.assertEqual(self.bridge.released,[self.keeper.owner])
    def test_scene_and_control_rectangles_must_fit_the_claimed_monitor(self):
        self.sync();value=target();value['excludeRects']=[dict(x=0,y=0,width=10,height=10)]
        self.assertEqual(self.sync(value)['state'],'idle')
        self.assertEqual(self.bridge.released,[self.keeper.owner])
    def test_unready_cover_without_identity_is_a_valid_occluder(self):
        value=target();value.pop('id');value['eligible']=False
        self.sync()
        self.assertEqual(self.sync(value)['count'],0)
        self.assertFalse(self.bridge.targets[0]['eligible'])
    def test_xwayland_destination_is_a_blocker_until_its_protocol_path_is_supported(self):
        self.sync()
        self.stash.clients[0]['xwayland']=True
        self.assertEqual(self.sync()['count'],0)
        self.assertFalse(self.bridge.targets[0]['eligible'])
        self.assertNotIn('window',self.bridge.targets[0])
    def test_always_reads_policy_from_settings_and_keeps_real_xwayland_inputs(self):
        self.stash.preferences.update(floatingPreviewInteraction='always', floatingPreviewKeyboard='click',
                                      floatingPreviewInteractionFps='30', floatingPreviewFullscreen='desktop')
        self.stash.clients[0]['xwayland']=True
        self.assertEqual(self.sync()['state'],'idle')
        state=self.sync(always=True)
        self.assertEqual(state['sceneOwner'],self.keeper.owner)
        self.assertEqual(state['count'],1)
        self.assertEqual(self.bridge.always,dict(keyboard=True,followPointer=False,fps=30,fullscreen='desktop',
                                                exitShortcut=dict(modmask=12,key='Escape')))
        for saved, wire in [('monitor','monitor'), ('uncapped','uncapped'), ('60',60)]:
            self.stash.preferences['floatingPreviewInteractionFps']=saved
            self.sync(always=True)
            self.assertEqual(self.bridge.always['fps'],wire)
        self.stash.preferences['floatingPreviewKeyboardFocus']='hover'
        self.sync(always=True)
        self.assertTrue(self.bridge.always['followPointer'])
        self.stash.preferences['floatingPreviewKeyboard']='mouse'
        self.sync(always=True)
        self.assertFalse(self.bridge.always['followPointer'])
        self.stash.preferences['floatingPreviewInteraction']='on'
        self.sync(always=True)
        self.assertIsNone(self.bridge.always)
        self.assertFalse(self.bridge.targets[0]['eligible'])

    def test_replaying_native_raises_requires_both_overlap_and_always(self):
        self.stash.preferences.update(floatingPreviewOverlap='allow',floatingPreviewInteraction='always')
        scene={'always':True,'raiseAck':7,'targets':[dict(target(),stackable=True)]}
        self.keeper.sync(scene)
        self.assertTrue(self.bridge.targets[0]['stackable'])
        self.assertEqual(self.bridge.always['raiseAck'],7)
        self.stash.preferences['floatingPreviewOverlap']='prevent'
        self.keeper.sync(scene)
        self.assertFalse(self.bridge.targets[0]['stackable'])
        self.assertNotIn('raiseAck',self.bridge.always)
        self.stash.preferences['floatingPreviewOverlap']='allow'
        self.keeper.sync(dict(scene,always=False))
        self.assertFalse(self.bridge.targets[0]['stackable'])
        self.assertIsNone(self.bridge.always)

    def test_handoff_requires_the_same_registered_identity_output_and_restore_reason(self):
        from unittest.mock import Mock
        self.stash.preferences['floatingPreviewInteraction']='always'
        self.sync(always=True)
        self.stash.restore=Mock(return_value={'action':'restored'})
        current=dict(self.keeper.registered)
        status=dict(handoffId=ID,handoffMonitor='LEFT',handoffOwner='f'*32,handoffReason='source-fullscreen',
                    desktopFullscreenPending=True)
        for changes in (dict(handoffMonitor='OTHER'),dict(handoffReason='outside-click'),dict(handoffId='c'*32)):
            self.keeper.finish_handoff(status|changes,current,self.stash.settings())
        self.keeper.finish_handoff(status,{(ID,'LEFT'):current[(ID,'LEFT')]|{'pid':999}},self.stash.settings())
        self.stash.restore.assert_not_called()
        self.bridge.interaction_handoff=Mock()
        self.keeper.finish_handoff(status,current,self.stash.settings())
        self.assertEqual(self.stash.restore.call_args.kwargs['handoff_owner'],status['handoffOwner'])
        self.assertEqual(self.stash.restore.call_args.kwargs['expected']['stableId'],'11')
        self.bridge.interaction_handoff.assert_called_once_with(status['handoffOwner'])

    def test_removing_last_card_finishes_the_fullscreen_handoff_before_worker_shutdown(self):
        self.stash.preferences['floatingPreviewInteraction']='always'
        self.sync(always=True)
        actions=[]
        def restore(*args, **kwargs):
            os.kill(os.getpid(),signal.SIGTERM)
            actions.append('restored')
            return {'action':'restored'}
        self.stash.restore=restore
        self.bridge.interaction_handoff=lambda owner: actions.append('fullscreen')
        previous=signal.signal(signal.SIGTERM,lambda *_: actions.append('shutdown'))
        try:
            status=dict(handoffId=ID,handoffMonitor='LEFT',handoffOwner='f'*32,handoffReason='source-fullscreen',
                        desktopFullscreenPending=True)
            self.keeper.finish_handoff(status,self.keeper.registered,self.stash.settings())
        finally:
            signal.signal(signal.SIGTERM,previous)
        self.assertEqual(actions,['restored','fullscreen','shutdown'])

    def test_initially_disabled_stale_or_blocked_scenes_never_load_native_code(self):
        for kind in ('mode','interaction','display','stale','blocker'):
            with self.subTest(kind=kind):
                self.setUp();value=target()
                if kind=='mode':self.stash.preferences['presentation']='dock'
                elif kind=='interaction':self.stash.preferences['floatingPreviewInteraction']='off'
                elif kind=='display':self.stash.monitors[0]['dpmsStatus']=False
                elif kind=='stale':self.stash.clients.clear()
                else:value['eligible']=False;value.pop('id')
                self.assertEqual(self.sync(value)['state'],'idle')
                self.assertEqual(self.bridge.ensures,0)
    def test_empty_scene_releases_without_building(self):
        self.assertEqual(self.keeper.sync({'targets':[]})['state'],'idle')
        self.assertEqual(self.bridge.ensures,0)
        self.sync();self.keeper.sync(None)
        self.assertEqual(self.bridge.released,[self.keeper.owner])
    def test_parser_rejects_ambiguous_ids_shapes_duplicate_keys_and_unbounded_values(self):
        examples=[]
        for key,value in (('id','no'),('eligible',1),('stackable','yes'),('order',True),('order',-1),('monitor','bad\nname'),('viewKey','')):
            item=target();item[key]=value;examples.append({'targets':[item]})
        item=target();item['bounds']['width']=float('nan');examples.append({'targets':[item]})
        item=target();item['excludeRects']=[item['rect']]*17;examples.append({'targets':[item]})
        examples.extend(({'targets':[target(),target()]},{'targets':[target()]*129},{'targets':{},'unknown':1},{'targets':[], 'always':1}))
        examples.extend({'targets':[target()],'raiseAck':v} for v in (-1, True, 9007199254740992))
        for value in examples:
            with self.subTest(value=value),self.assertRaises(ValueError):targets_request(value)


@unittest.skipUnless(shutil.which('lua'),'Standalone Lua unavailable')
class DragLuaTests(unittest.TestCase):
    def test_real_lua_marshalling_preserves_identity_and_exact_region_geometry(self):
        version=(Path(__file__).resolve().parents[1]/'native/version.txt').read_text().strip()
        class Native:
            def call(self, method, code):
                prelude=('local api={status=function() return {protocol=1,version='+json.dumps(version)+',capabilities={dragDrop=true}} end,update=function() end,'
                         +'drag_release=function() end,drag_targets=function(v) '
                         +'assert(v.owner=="'+'b'*32+'");assert(#v.targets==1);local t=v.targets[1];'
                         +'assert(t.eligible and t.window.id=="'+ID+'" and t.window.stable_id=="11");'
                         +'assert(t.rect.x==-1790 and t.bounds.width==340 and t.order==3);'
                         +'return {dragActive=true,targetId="'+ID+'",dropRevision=2,targetRevision=3} end};'
                         +'hl={plugin={window_stash_preview=api}}\n')
                process=subprocess.run(['lua','-'],input=prelude+'local value=(function()\n'+code+'\nend)();print(value)',
                                       capture_output=True,text=True,check=False)
                if process.returncode:raise RuntimeError(process.stderr)
                return process.stdout.strip()
        stash=StashFixture();keeper=DragKeeper(stash,BridgeFixture())
        entries=keeper.validated(targets_request({'targets':[target()]}))
        result=DragBridge(Native()).update_targets('b'*32,entries)
        self.assertEqual(result,dict(dragActive=True,targetId=ID,dropRevision=2,targetRevision=3))
