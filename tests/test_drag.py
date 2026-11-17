"""Drop regions must not grant access to stale or out-of-scope windows."""
import contextlib
import copy
import json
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
    def read(self, name):
        return copy.deepcopy(dict(clients=self.clients,monitors=self.monitors)[name])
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
    def update_targets(self, owner, targets):
        self.targets = copy.deepcopy(targets)
        return dict(dragActive=False,targetId='',dropRevision=0,targetRevision=0)
    def release_targets(self, owner):
        self.released.append(owner)


class DropValidationTests(unittest.TestCase):
    def setUp(self):
        self.stash, self.bridge = StashFixture(), BridgeFixture()
        self.keeper = DragKeeper(self.stash,self.bridge)
    def sync(self, value=None):
        return self.keeper.sync(dict(targets=[target() if value is None else value]))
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
        for key,value in (('id','no'),('eligible',1),('order',True),('order',-1),('monitor','bad\nname'),('viewKey','')):
            item=target();item[key]=value;examples.append({'targets':[item]})
        item=target();item['bounds']['width']=float('nan');examples.append({'targets':[item]})
        item=target();item['excludeRects']=[item['rect']]*17;examples.append({'targets':[item]})
        examples.extend(({'targets':[target(),target()]},{'targets':[target()]*129},{'targets':{},'unknown':1}))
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
