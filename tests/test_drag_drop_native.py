"""Exercise production DND hit testing and Wayland data-device coordinate hooks."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from test_fullscreen_native_memory import production_function

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>
template<class T> using SP=std::shared_ptr<T>;
template<class T> struct WP:std::weak_ptr<T> {
 using std::weak_ptr<T>::weak_ptr;
 using std::weak_ptr<T>::operator=;
 explicit operator bool() const{return !this->expired();}
};
using Clock=std::chrono::steady_clock;
using xkb_keysym_t=uint32_t;
constexpr xkb_keysym_t XKB_KEY_NoSymbol=0;
struct Vector2D {
 double x=0,y=0;
 Vector2D& operator+=(const Vector2D& value) {x+=value.x;y+=value.y;return *this;}
 Vector2D& operator*=(double value) {x*=value;y*=value;return *this;}
};
struct CBox {
 double x=0,y=0,w=0,h=0;
 bool containsPoint(const Vector2D& point) const {return point.x>=x && point.y>=y && point.x<x+w && point.y<y+h;}
};
struct CWLSurfaceResource:std::enable_shared_from_this<CWLSurfaceResource> {
 bool m_mapped=true,preview=false;
 void* owner=reinterpret_cast<void*>(1);
 SP<CWLSurfaceResource> child;
 Vector2D offset;
 auto at(Vector2D point,bool) {return std::pair{child?child:shared_from_this(),Vector2D{point.x-offset.x,point.y-offset.y}};}
 void* client() const {return owner;}
};
struct Surface {SP<CWLSurfaceResource> root=std::make_shared<CWLSurfaceResource>();auto resource() const{return root;}};
struct Geometry {Vector2D origin;Vector2D pos() const{return origin;}};
struct XDG {struct {Geometry geometry;} m_current;};
struct Workspace {std::string m_name="special:window-stash";};
struct Rule {
 bool noShare=false,tagged=true;
 struct Value {bool value;bool valueOrDefault() const{return value;}};
 Value noScreenShare() const{return{noShare};}
 struct Tags {Rule* owner;bool isTagged(const std::string&,bool) const{return owner->tagged;}} m_tagKeeper{this};
};
namespace Desktop::View {struct IGeometric {enum {GEOMETRIC_CURRENT};};}
struct CWindow {
 int pid=100;uint64_t m_stableID=42;bool m_isMapped=true,m_isX11=false,ready=true,constrained=false;
 double m_X11SurfaceScaledBy=1;
 SP<Workspace> m_workspace=std::make_shared<Workspace>();
 SP<Rule> m_ruleApplicator=std::make_shared<Rule>();
 SP<XDG> m_xdgSurface;
 SP<Surface> surface=std::make_shared<Surface>();
 int getPID() const{return pid;}
 auto wlSurface() const{return surface;}
 Vector2D size(int) const{return{1000,600};}
};
using PHLWINDOW=SP<CWindow>;
struct Monitor {bool available=true,m_dpmsStatus=true;std::array<std::vector<int>,4> m_layerSurfaceLayers;};
using PHLMONITORREF=WP<Monitor>;
namespace State {struct MonitorState {bool contains(SP<Monitor> monitor) const{return monitor && monitor->available;}};auto monitors=std::make_unique<MonitorState>();auto& monitorState(){return monitors;}}
using PHLLS=SP<int>;
namespace Desktop {
struct HitTester {
 static SP<CWLSurfaceResource> foreground,popup;
 SP<CWLSurfaceResource> layerPopupSurfaceAt(const Vector2D&,SP<Monitor>,Vector2D*,PHLLS*) const{return popup;}
 SP<CWLSurfaceResource> layerSurfaceAt(const Vector2D&,std::vector<int>*,Vector2D*,PHLLS*) const{return foreground;}
};
SP<CWLSurfaceResource> HitTester::foreground;
SP<CWLSurfaceResource> HitTester::popup;
struct ViewState {HitTester hitTest() const{return {};}};auto views=std::make_unique<ViewState>();auto& viewState(){return views;}
}
struct SourceGeometry {bool ready;};
struct Identity {std::string id,tag;uintptr_t address=0;int pid=0;uint64_t stable=0;WP<CWindow> window;};
constexpr auto WORKSPACE="special:window-stash";
bool sourceHasConstraint(const Identity& identity){return identity.window.lock()->constrained;}
SourceGeometry sourceGeometryDetails(const Identity& identity){return{identity.window.lock()->ready};}
struct CWLDataDeviceProtocol {bool active=false,focusedDevice=true;int aborts=0;bool dndActive() const{return active;}void abortDndIfPresent(){++aborts;active=false;focusedDevice=false;}};
namespace PROTO {auto data=std::make_unique<CWLDataDeviceProtocol>();}
struct Input {Vector2D position{480,244};std::vector<int> m_exclusiveLSes;Vector2D getMouseCoordsInternal() const{return position;}bool isConstrained() const{return false;}};
auto g_pInputManager=std::make_unique<Input>();
struct Lock {bool locked=false;bool isSessionLocked() const{return locked;}};
auto g_pSessionLockManager=std::make_unique<Lock>();
struct Signal {int calls=0;void emit(){++calls;}};
struct SeatGrab {bool m_pointer=true;};
struct CSeatManager {SP<SeatGrab> m_seatGrab;struct {WP<CWLSurfaceResource> dndPointerFocus;} m_state;struct {Signal dndPointerFocusChange;} m_events;};
auto g_pSeatManager=std::make_unique<CSeatManager>();
using wl_fixed_t = int32_t;
wl_fixed_t wl_fixed_from_double(double value) {return std::lround(value*256);}
struct CWlDataDevice {void* owner=reinterpret_cast<void*>(1);void* client() const{return owner;}};
struct CWLDataDeviceResource {void* owner=reinterpret_cast<void*>(1);void* client() const{return owner;}};
struct IDataOffer {};
struct Event {std::string name,payload;};
struct EventManager {std::vector<Event> events;void postEvent(Event event){events.push_back(event);}};
auto g_pEventManager=std::make_unique<EventManager>();
struct CFunctionHook {void* m_original;};
CFunctionHook *dragFocusHook,*dragEnterHook,*dragMotionHook,*dragFinishHook;
bool superClickSurfaceValid(const SP<CWLSurfaceResource>& surface){return surface && surface->preview;}
bool reloadPending=false,dragDropSupported=true,cancellingDrag=false,dragObserved=false,startingDrag=false,dragPreviewUsed=false;
uint32_t dragTargetRevision=0,dragDropRevision=0;
struct Layout {Layout* dragController(){return this;}bool target() const{return false;}};
auto g_layoutManager=std::make_unique<Layout>();
bool ownsPopupGrab(const PHLWINDOW&){return false;}
bool endingInteraction=false;
struct Interaction {std::string sceneOwner;};
struct EndedInteraction {std::string sceneOwner,id;bool restoreRequested=true,handedOff=false;Clock::time_point handoffDeadline;};
std::optional<Interaction> interaction;
std::vector<EndedInteraction> endedInteractions;
std::set<uint32_t> ordinaryButtons,releasedButtons;
'''

CALLER = r'''
int enterCount=0,motionCount=0,dropCount=0,focusCount=0,finishCount=0,postDropAccesses=0;
Vector2D received;
SP<CWLSurfaceResource> entered;
void focusOriginal(CSeatManager* seat,SP<CWLSurfaceResource> surface,const Vector2D& local){++focusCount;if(surface){seat->m_state.dndPointerFocus=surface;PROTO::data->focusedDevice=true;}received=local;}
void enterOriginal(CWLDataDeviceResource*,uint32_t,SP<CWLSurfaceResource> surface,const Vector2D& local,SP<IDataOffer>){++enterCount;entered=surface;received=local;}
void motionOriginal(CWlDataDevice*,uint32_t,wl_fixed_t x,wl_fixed_t y){++motionCount;received={x/256.0,y/256.0};}
void dropOriginal(CWLDataDeviceResource*){++dropCount;}
CWLDataDeviceResource* currentDevice;
void finishOriginal(CWLDataDeviceProtocol* protocol){++finishCount;dropOriginal(currentDevice);assert(protocol->focusedDevice);++postDropAccesses;}
void expectPoint(double x,double y){assert(std::abs(received.x-x)<.001 && std::abs(received.y-y)<.001);}
int main(){
 CFunctionHook focus{reinterpret_cast<void*>(&focusOriginal)},enter{reinterpret_cast<void*>(&enterOriginal)},motion{reinterpret_cast<void*>(&motionOriginal)},finish{reinterpret_cast<void*>(&finishOriginal)};
 dragFocusHook=&focus;dragEnterHook=&enter;dragMotionHook=&motion;dragFinishHook=&finish;
 auto preview=std::make_shared<CWLSurfaceResource>();preview->preview=true;Desktop::HitTester::foreground=preview;
 auto window=std::make_shared<CWindow>();auto monitor=std::make_shared<Monitor>();
 Identity identity{"exact","window-stash-exact",reinterpret_cast<uintptr_t>(window.get()),window->pid,window->m_stableID,window};
 DragTarget target{identity,monitor,{190,90,420,270},{200,100,400,240},{},1,true};
 dragTargetOwners["owner"]={Clock::now()+std::chrono::seconds(2),{target},std::nullopt,false,{}};
 std::string scene;
 assert(!alwaysTarget({480,244},scene)); // Manual DND registration grants no input.
 dragTargetOwners["owner"].always.emplace();
 assert(alwaysTarget({480,244},scene) && scene=="owner");
 window->m_isX11=true;
 assert(alwaysTarget({480,244},scene) && !dragHitAt({480,244}).destination);
 window->m_isX11=false;
 ordinaryButtons.insert(272);
 assert(!alwaysTarget({480,244},scene)); // A public application owns this physical grab.
 ordinaryButtons.clear();
 endedInteractions.push_back({"owner",identity.id,true,false,Clock::now()+std::chrono::seconds(2)});
 assert(!alwaysTarget({480,244},scene)); // A requested restoration cannot be re-entered.
 endedInteractions.back().handoffDeadline=Clock::now();
 assert(alwaysTarget({480,244},scene));
 interaction.emplace();assert(!alwaysTarget({480,244},scene));
 interaction.reset();
 dragTargetOwners["owner"].always.reset();
 auto hit=dragHitAt({480,244});assert(hit.destination && hit.destination->identity.id==identity.id);
 assert(std::abs(hit.local.x-700)<.001 && std::abs(hit.local.y-360)<.001);
 assert(!dragHitAt({195,95}).destination); // Title/frame never falls through.
 auto blocker=target;blocker.identity.reset();blocker.eligible=false;blocker.order=2;
 dragTargetOwners["owner"].targets.push_back(blocker);assert(!dragHitAt({480,244}).destination);
 blocker.bounds={800,100,100,100};blocker.excluded={{470,230,40,40}};
 dragTargetOwners["owner"].targets.back()=blocker;assert(!dragHitAt({480,244}).destination);
 dragTargetOwners["owner"].targets.pop_back();
 auto occlusion=std::make_shared<CWLSurfaceResource>();Desktop::HitTester::foreground=occlusion;
 assert(!dragHitAt({480,244}).destination);Desktop::HitTester::foreground=preview;
 Desktop::HitTester::popup=occlusion;assert(!dragHitAt({480,244}).destination);Desktop::HitTester::popup.reset();
 for(int condition=0;condition<8;++condition){
  if(condition==0)window->m_ruleApplicator->noShare=true;
  if(condition==1)window->ready=false;
  if(condition==2)window->constrained=true;
  if(condition==3)monitor->m_dpmsStatus=false;
  if(condition==4)window->m_workspace->m_name="public";
  if(condition==5)window->m_stableID++;
  if(condition==6)window->m_ruleApplicator->tagged=false;
  if(condition==7)window->m_isX11=true;
  assert(!dragHitAt({480,244}).destination);
  window->m_ruleApplicator->noShare=false;window->ready=true;window->constrained=false;monitor->m_dpmsStatus=true;
  window->m_workspace->m_name=WORKSPACE;window->m_stableID=identity.stable;window->m_ruleApplicator->tagged=true;
  window->m_isX11=false;
 }
 // Signed output coordinates and XDG client origins keep the same transform.
 auto negative=target;negative.bounds={-1410,-510,420,270};negative.rect={-1400,-500,400,240};
 dragTargetOwners["owner"].targets={negative};hit=dragHitAt({-1120,-356});
 assert(hit.destination && std::abs(hit.local.x-700)<.001 && std::abs(hit.local.y-360)<.001);
 window->m_xdgSurface=std::make_shared<XDG>();window->m_xdgSurface->m_current.geometry.origin={5,7};
 hit=dragHitAt({-1120,-356});assert(hit.destination && std::abs(hit.local.x-705)<.001 && std::abs(hit.local.y-367)<.001);
 window->m_xdgSurface.reset();dragTargetOwners["owner"].targets={target};
 // A genuine data offer remains owned by the compositor. Only private target
 // surface/coordinates change; normal destinations retain their original path.
 auto publicSurface=std::make_shared<CWLSurfaceResource>();publicSurface->owner=reinterpret_cast<void*>(2);
 CWlDataDevice wireDevice;CWLDataDeviceResource device;currentDevice=&device;auto offer=std::make_shared<IDataOffer>();PROTO::data->active=true;
 dragPointerFocus(g_pSeatManager.get(),preview,{280,144});
 assert(dragDestination && g_pSeatManager->m_state.dndPointerFocus.lock()==window->surface->root);expectPoint(700,360);
 dragEnter(&device,1,window->surface->root,{500,300},offer);assert(enterCount==1);expectPoint(700,360);
 dragMotion(&wireDevice,1,-999,-999);assert(motionCount==1);expectPoint(700,360);
 CWlDataDevice otherClient;otherClient.owner=reinterpret_cast<void*>(2);
 dragMotion(&otherClient,1,wl_fixed_from_double(1.5),wl_fixed_from_double(3.75));expectPoint(1.5,3.75);
 assert(consumeDragActivation(window,false) && !consumeDragActivation(window,true));
 dragFinish(PROTO::data.get());assert(dropCount==1 && dragFeedback && dragDropRevision==1 && postDropAccesses==1);
 PROTO::data->active=false;dragObserved=true;synchronizeDrag();
 assert(!dragSource && !dragDestination && dragFeedback && consumeDragActivation(window,false));
 dragFeedback->expires=Clock::now()-std::chrono::seconds(1);synchronizeDrag();assert(!dragFeedback && !consumeDragActivation(window,false));
 PROTO::data->active=true;dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 dragPointerFocus(g_pSeatManager.get(),publicSurface,{23,31});assert(!dragDestination && g_pSeatManager->m_state.dndPointerFocus.lock()==publicSurface);
 dragMotion(&wireDevice,1,wl_fixed_from_double(23.25),wl_fixed_from_double(31.5));expectPoint(23.25,31.5);dragFinish(PROTO::data.get());assert(dropCount==2 && dragDropRevision==1 && PROTO::data->aborts==0 && postDropAccesses==2);
 // Source-local subsurface coordinates are resolved through the real tree.
 window->surface->root->child=std::make_shared<CWLSurfaceResource>();window->surface->root->offset={15,20};
 dragPointerFocus(g_pSeatManager.get(),preview,{0,0});expectPoint(685,340);
 assert(g_pSeatManager->m_state.dndPointerFocus.lock()==window->surface->root->child);
 dragEnter(&device,1,window->surface->root->child,{500,300},offer);expectPoint(685,340);
 window->surface->root->child.reset();window->surface->root->offset={};
 dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 // A stationary pointer does not authorize a late drop after scene invalidation.
 dragTargetOwners["owner"].targets[0].eligible=false;
 const auto before=dropCount,beforeFinish=finishCount;dragFinish(PROTO::data.get());
 assert(dropCount==before && finishCount==beforeFinish && !PROTO::data->active && PROTO::data->aborts==1 && !dragDestination);
 dragTargetOwners["owner"].targets[0].eligible=true;PROTO::data->active=true;
 dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 dragTargetOwners["owner"].targets[0].rect.w+=1;synchronizeDrag();
 assert(!PROTO::data->active && PROTO::data->aborts==2 && !dragDestination);
 dragTargetOwners["owner"].targets={target};PROTO::data->active=true;
 dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 dragTargetOwners["owner"].expires=Clock::now()-std::chrono::seconds(1);synchronizeDrag();
 assert(dragTargetOwners.empty() && !PROTO::data->active && PROTO::data->aborts==3);
 synchronizeDrag();assert(PROTO::data->aborts==3);
 dragSource=identity;PROTO::data->active=true;cancelSourceDrag("unrelated");assert(PROTO::data->active);
 cancelSourceDrag(identity.id);assert(!PROTO::data->active && PROTO::data->aborts==4 && !dragSource);
 // Empty desktop focus clears the private offer and aborts before the
 // protocol's drop stack can dereference its former focusedDevice.
 dragTargetOwners["owner"]={Clock::now()+std::chrono::seconds(2),{target},std::nullopt,false,{}};PROTO::data->active=true;
 dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 dragPointerFocus(g_pSeatManager.get(),nullptr,{0,0});
 assert(!dragDestination && !dragFeedback && g_pSeatManager->m_state.dndPointerFocus.expired());
 assert(g_pSeatManager->m_events.dndPointerFocusChange.calls==1);
 const auto emptyFinish=finishCount;dragFinish(PROTO::data.get());
 assert(finishCount==emptyFinish && !PROTO::data->active && PROTO::data->aborts==5);
 // A newly covering foreign layer invalidates even a stationary pointer.
 PROTO::data->active=true;dragPointerFocus(g_pSeatManager.get(),preview,{0,0});
 Desktop::HitTester::foreground=occlusion;dragFinish(PROTO::data.get());
 assert(finishCount==emptyFinish && !PROTO::data->active && PROTO::data->aborts==6);
 assert(focusCount>0 && entered && !g_pEventManager->events.empty());
}
'''


@unittest.skipUnless(shutil.which('c++'), 'Native drag/drop routing requires a C++ compiler')
class DragDropNativeTests(unittest.TestCase):
    def test_owned_hit_testing_coordinate_mapping_and_lifecycle(self):
        source=(ROOT/'native/preview.cpp').read_text()
        structures='\n'.join(re.search(r'^struct '+name+r' \{.*?^\};',source,re.M|re.S)[0]
                             for name in ('InputPolicy','DragTarget','PreviewRaise','DragTargetLease','DragDestination','DragFeedback','DragHit'))
        state='''
std::unordered_map<std::string,DragTargetLease> dragTargetOwners;
std::optional<DragDestination> dragDestination;
std::optional<Identity> dragSource;
std::optional<DragFeedback> dragFeedback;
'''
        names=(('void','postPreviewEvent'),('bool','hasExclusiveKeyboardLayer'),('bool','sameWindow'),('bool','protocolDragActive'),('bool','validDragIdentity'),
               ('void','emitDragTarget'),('void','setDragDestination'),('void','cancelPreviewDrag'),
               ('void','cancelSourceDrag'),('bool','dragTargetAvailable'),('bool','dragTargetPhysicallyVisible'),('bool','dragDestinationRegistered'),
               (r'const DragTarget\*','frontTarget'),('DragHit','dragHitAt'),('bool','pendingAlwaysHandoff'),
               (r'const DragTarget\*','alwaysTarget'),('bool','consumeDragActivation'),('void','synchronizeDrag'),
               ('void','dragPointerFocus'),('void','dragEnter'),('void','dragMotion'),('void','dragFinish'))
        functions='\n'.join(production_function(result,name) for result,name in names)
        with tempfile.TemporaryDirectory(prefix='stash-drag-drop-native-') as temporary:
            test_source=Path(temporary)/'test.cpp';binary=Path(temporary)/'test'
            rate=re.search(r'^enum class FrameRate \{[^}]+\};',source,re.M)[0]
            test_source.write_text(PRELUDE+rate+'\n'+structures+state+functions+CALLER)
            compiled=subprocess.run(['c++','-std=c++20','-O1','-g','-fsanitize=address','-fno-omit-frame-pointer',
                                     '-Wall','-Wextra','-Werror',str(test_source),'-o',str(binary)],
                                    capture_output=True,text=True,timeout=40)
            self.assertEqual(compiled.returncode,0,compiled.stderr)
            result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=10,
                                  env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1'))
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':
    unittest.main()
