"""Run the production Super-click routing against a compositor boundary stub."""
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
#include <cmath>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <vector>
template<class T> using SP = std::shared_ptr<T>;
template<class T> using WP = std::weak_ptr<T>;
struct Vector2D { double x = 0, y = 0; };
struct CWLSurfaceResource { bool m_mapped = true; };
namespace Desktop::View {
struct View { virtual ~View() = default; };
struct CWLSurface {
 SP<CWLSurfaceResource> root;
 SP<View> owner;
 static SP<CWLSurface> current;
 static SP<CWLSurface> fromResource(SP<CWLSurfaceResource> resource) {
  return current && current->root == resource ? current : nullptr;
 }
 SP<View> view() const { return owner; }
 SP<CWLSurfaceResource> resource() const { return root; }
};
SP<CWLSurface> CWLSurface::current;
struct CLayerSurface : View {
 bool m_mapped = true, visible = true;
 std::string m_namespace = "omarchy-window-stash-interactive-previews";
 SP<CWLSurface> root;
 bool aliveAndVisible() const { return visible; }
 SP<CWLSurface> wlSurface() const { return root; }
 static SP<CLayerSurface> fromView(SP<View> view) { return std::dynamic_pointer_cast<CLayerSurface>(view); }
};
}
using PHLLS = SP<Desktop::View::CLayerSurface>;
struct Monitor { std::array<std::vector<int>,4> m_layerSurfaceLayers; };
namespace Desktop {
struct ViewHitTester {
 static SP<CWLSurfaceResource> popup;
 static std::array<SP<CWLSurfaceResource>,4> surfaces;
 SP<CWLSurfaceResource> layerPopupSurfaceAt(const Vector2D&,SP<Monitor>,Vector2D*,PHLLS*) const {return popup;}
 SP<CWLSurfaceResource> layerSurfaceAt(const Vector2D&,std::vector<int>* layers,Vector2D*,PHLLS*) const {
  return layers->empty() ? nullptr : surfaces[layers->front()];
 }
};
SP<CWLSurfaceResource> ViewHitTester::popup;
std::array<SP<CWLSurfaceResource>,4> ViewHitTester::surfaces;
struct ViewState { ViewHitTester hitTest() const {return {};}};
auto state=std::make_unique<ViewState>();
auto& viewState() {return state;}
}
struct Input {
 bool constrained = false;
 std::vector<int> m_exclusiveLSes;
 uint32_t modifiers = 64;
 Vector2D position{300,200};
 bool isConstrained() const { return constrained; }
 uint32_t getModsFromAllKBs() const { return modifiers; }
 Vector2D getMouseCoordsInternal() const { return position; }
};
struct SeatGrab { bool m_pointer = true; };
struct Seat { struct { WP<CWLSurfaceResource> pointerFocus; } m_state; SP<SeatGrab> m_seatGrab;
 void sendPointerFrame() {} void setPointerFocus(SP<CWLSurfaceResource> surface,const Vector2D&) {m_state.pointerFocus=surface;}
 void sendPointerMotion(uint32_t,const Vector2D&) {} void sendPointerButton(uint32_t,uint32_t,uint32_t) {}
};
struct Lock { bool locked = false; bool isSessionLocked() const { return locked; } };
struct Drag { bool dragging = false; void* target() const { return dragging ? (void*)this : nullptr; } };
struct Layout { Drag drag; Drag* dragController() { return &drag; } };
struct IPCEvent { std::string name, payload; };
struct EventManager {
 std::vector<IPCEvent> events;
 std::function<void()> onPost;
 void postEvent(IPCEvent event) { events.push_back(event); if (onPost) onPost(); }
};
namespace Pointer::Cursor {
enum Group {CURSOR_OVERRIDE_UNKNOWN=0,CURSOR_OVERRIDE_WINDOW_EDGE,CURSOR_OVERRIDE_DND,CURSOR_OVERRIDE_SPECIAL_ACTION};
struct Controller {
 std::array<std::string,4> values;
 int sets=0,unsets=0;
 std::function<void()> onSet;
 void setOverride(const std::string& name,Group group) {values[group]=name;++sets;if(onSet) onSet();}
 void unsetOverride(Group group) {values[group].clear();++unsets;}
};
auto overrideController=std::make_unique<Controller>();
}
auto g_pInputManager = std::make_unique<Input>();
auto g_pSeatManager = std::make_unique<Seat>();
auto g_pSessionLockManager = std::make_unique<Lock>();
auto g_layoutManager = std::make_unique<Layout>();
auto g_pEventManager = std::make_unique<EventManager>();
struct PressedKey { std::string keyName; };
struct KeybindManager { std::vector<PressedKey> m_pressedKeys; };
auto g_pKeybindManager = std::make_unique<KeybindManager>();
struct Interaction { bool followPointer=false; WP<Monitor> monitor; std::set<uint32_t> buttons; std::string owner="source",sceneOwner; uint64_t motionEvents=0; };
std::optional<Interaction> interaction;
std::set<uint32_t> releasedButtons;
std::set<uint32_t> managementButtons,ordinaryButtons;
bool endingInteraction = false, reloadPending = false, activeContentHit = false, activeManagementHit = false;
std::optional<Vector2D> routedPointer;
bool cancellingDrag = false;
bool protocolDragActive() { return false; }
struct Target { std::optional<int> identity; int rect=0; };
struct Point {SP<CWLSurfaceResource> surface;Vector2D local;};
const Target* updateHoverFocus(const Vector2D&,std::string&) {return nullptr;}
void setAlwaysHover(const std::string&,const Target*) {}
Point inputPoint(const Vector2D&,int,int) {return {};}
void notifyAlways(const std::string&) {}
SP<Monitor> alwaysMonitor;
SP<Monitor> alwaysPointerMonitor(const Vector2D&) { return alwaysMonitor; }
bool contentHit(const Vector2D&) { return activeContentHit; }
bool managementHit(const Vector2D&) { return activeManagementHit; }
bool validateInteraction() { return interaction.has_value() && !endingInteraction; }
bool currentOwner(const std::string& owner) { return interaction && interaction->owner==owner; }
int routedMotion=0;
bool focusPoint(const Vector2D&,uint32_t) {++routedMotion;return true;}
uint32_t eventTime() {return 0;}
void endInteraction(const std::string&) {interaction.reset();}
constexpr uint32_t WL_POINTER_BUTTON_STATE_RELEASED = 0, WL_POINTER_BUTTON_STATE_PRESSED = 1;
struct IPointer { struct SButtonEvent { uint32_t button, state; }; };
namespace Event { struct SCallbackInfo { bool cancelled = false; }; }
'''

CALLER = r'''
int main() {
 using namespace Desktop::View;
 auto source = std::make_shared<CWLSurfaceResource>();
 auto wrapper = std::make_shared<CWLSurface>();
 auto layer = std::make_shared<CLayerSurface>();
 wrapper->root = source; wrapper->owner = layer; layer->root = wrapper;
 CWLSurface::current = wrapper; g_pSeatManager->m_state.pointerFocus = source;
 auto press = [] { Event::SCallbackInfo info; bool result = superClickButton({272,1},info); assert(result == info.cancelled); return result; };
 auto release = [] { Event::SCallbackInfo info; bool result = superClickButton({272,0},info); assert(result == info.cancelled); return result; };
 auto resizePress = [] {Event::SCallbackInfo info;bool result=superClickButton({273,1},info);assert(result==info.cancelled);return result;};
 auto resizeRelease = [] {Event::SCallbackInfo info;bool result=superClickButton({273,0},info);assert(result==info.cancelled);return result;};
 auto lastPhase = [] { auto& event = g_pEventManager->events.back(); assert(event.name == "window-stash-super-click"); return event.payload.substr(event.payload.find(',')+1).substr(0,event.payload.substr(event.payload.find(',')+1).find(',')); };
 auto resizePhase = [] {auto& event=g_pEventManager->events.back();assert(event.name=="window-stash-super-resize");return event.payload.substr(event.payload.find(',')+1).substr(0,event.payload.substr(event.payload.find(',')+1).find(','));};
 assert(superClickSurface() == source);
 assert(press() && superClickGesture && superClickGesture->serial == 1 && lastPhase() == "press");
 g_pInputManager->modifiers = 0; // Super may be released before the mouse.
 assert(release() && !superClickGesture && lastPhase() == "release");
 assert(!release() && g_pEventManager->events.size() == 2);
 // The compositor's real modifier mask, not a Qt/focused-client flag, decides.
 for (uint32_t modifiers : {0U,1U,4U,8U,65U,68U,72U,77U}) {
  g_pInputManager->modifiers = modifiers; assert(!press() && !superClickGesture);
 }
 g_pInputManager->modifiers = 64 | 2 | 16; // Lock modifiers do not change chord.
 assert(press()); assert(release() && lastPhase() == "release");
 g_pInputManager->modifiers = 64;
 // Motion belongs to the same serial. A drag never turns back into click
 // activation after returning to its starting point.
 assert(press()); auto dragSerial = superClickGesture->serial;
 superClickMotion({307,200},true); assert(lastPhase() == "move" && superClickGesture->serial == dragSerial);
 superClickMotion({300,200},true); assert(lastPhase() == "move");
 assert(release() && lastPhase() == "drag-release");
 assert(press()); superClickMotion({303,204},true); assert(lastPhase() == "move");
 assert(release() && lastPhase() == "release");
 // Another physical button can follow its normal route but cancels activation.
 assert(press()); Event::SCallbackInfo other;
 assert(!superClickButton({273,1},other) && !other.cancelled);
 assert(release() && lastPhase() == "cancel");
 // Only a real mapped root of the dedicated layer participates; a similarly
 // named popup, ordinary layer/window or stale pointer surface never arms it.
 layer->m_namespace = "omarchy-window-stash"; assert(!press());
 layer->m_namespace = "omarchy-window-stash-interactive-previews";
 auto alternate = std::make_shared<CWLSurfaceResource>();
 layer->root = std::make_shared<CWLSurface>(); layer->root->root = alternate;
 assert(!press()); layer->root = wrapper;
 source->m_mapped = false; assert(!press()); source->m_mapped = true;
 layer->m_mapped = false; assert(!press()); layer->m_mapped = true;
 layer->visible = false; assert(!press()); layer->visible = true;
 wrapper->owner = std::make_shared<View>(); assert(!press()); wrapper->owner = layer;
 g_pSeatManager->m_state.pointerFocus = alternate; assert(!press());
 g_pSeatManager->m_state.pointerFocus = source;
 // A fast resize can outrun the previous frame's input region. The scoped
 // stream continues while the original layer remains valid, without allowing
 // focus loss to replay click activation if the pointer returns.
 assert(press()); g_pSeatManager->m_state.pointerFocus = alternate; superClickMotion({340,240},true);
 assert(lastPhase() == "move" && !superClickGesture->cancelled && superClickGesture->clickCancelled);
 g_pSeatManager->m_state.pointerFocus = source; assert(release() && lastPhase() == "drag-release");
 assert(press()); g_pSeatManager->m_state.pointerFocus = alternate; superClickMotion({300,200},true);
 g_pSeatManager->m_state.pointerFocus = source; assert(release() && lastPhase() == "cancel");
 assert(press()); cancelSuperClick(); assert(superClickGesture);
 auto cancelledCount = g_pEventManager->events.size(); superClickMotion({350,250},true);
 assert(g_pEventManager->events.size() == cancelledCount);
 assert(release() && lastPhase() == "cancel");
 // Losing mapping, namespace or the exact root cancels a held drag even if
 // ordinary pointer focus has already left it.
 for (int change = 0; change < 3; ++change) {
  assert(press()); g_pSeatManager->m_state.pointerFocus = alternate;
  if (change == 0) source->m_mapped = false;
  if (change == 1) layer->m_namespace = "other";
  if (change == 2) layer->root->root = alternate;
  superClickMotion({350,250},true); assert(superClickGesture->cancelled && lastPhase() == "press");
  assert(release() && lastPhase() == "cancel");
  source->m_mapped = true; layer->m_namespace = "omarchy-window-stash-interactive-previews";
  layer->root->root = source; g_pSeatManager->m_state.pointerFocus = source;
 }
 // Native reload/lock/exclusive/constraint/drag are fail-closed. A reload that
 // is cancelled while held must not replay the previously invalidated click.
 auto blocked = [&](bool& flag) { flag = true; assert(!press()); flag = false; };
 blocked(endingInteraction); blocked(reloadPending);
 blocked(g_pSessionLockManager->locked); blocked(g_pInputManager->constrained);
 blocked(g_layoutManager->drag.dragging);
 g_pInputManager->m_exclusiveLSes.push_back(1); assert(!press()); g_pInputManager->m_exclusiveLSes.clear();
 g_pSeatManager->m_seatGrab = std::make_shared<SeatGrab>(); assert(!press()); g_pSeatManager->m_seatGrab.reset();
 // Selecting B while A remains interactive is valid only outside A's content
 // and implicit grab, with no other ordinary or synthesized button held. The
 // existing lease is not ended early: frontend replacement owns that handoff.
 interaction.emplace(); assert(press() && interaction);
 assert(release() && lastPhase() == "release" && interaction);
 interaction->buttons.insert(272); assert(!press()); interaction->buttons.clear();
 activeContentHit = true; assert(press() && release()); activeContentHit = false;
 // An already scoped Super corner may cross active content before the helper
 // acknowledges stopping, without cancelling or routing motion to the app.
 assert(press()); activeContentHit = true;
 Event::SCallbackInfo superMotion; mouseMove({350,250},superMotion);
 assert(lastPhase()=="move" && !superClickGesture->cancelled && routedMotion==0 && !superMotion.cancelled);
 assert(release() && lastPhase()=="drag-release");activeContentHit=false;
 interaction.reset();
 g_pKeybindManager->m_pressedKeys.push_back({"mouse:274"}); assert(!press());
 g_pKeybindManager->m_pressedKeys.clear();
 releasedButtons.insert(272); assert(!press()); releasedButtons.clear();
 ordinaryButtons.insert(274); assert(!press()); ordinaryButtons.clear();
 g_pKeybindManager->m_pressedKeys.push_back({"A"}); assert(press());
 assert(release() && lastPhase() == "release"); g_pKeybindManager->m_pressedKeys.clear();
 assert(press()); reloadPending = true; cancelSuperClick(); reloadPending = false;
 assert(superClickGesture && release() && lastPhase() == "cancel");
 assert(press()); superClickMotion({350,250},true); assert(lastPhase() == "move");
 reloadPending = true; superClickMotion({360,260},true);
 assert(superClickGesture->cancelled && release() && lastPhase() == "cancel"); reloadPending = false;
 assert(press()); g_pSessionLockManager->locked = true;
 assert(release() && lastPhase() == "cancel"); g_pSessionLockManager->locked = false;
 // Even an expired weak surface cannot compare equal to an absent focus and
 // accidentally validate a click. No source or replacement is ever targeted.
 assert(press()); wrapper->root.reset(); source.reset();
 assert(release() && lastPhase() == "cancel");
 source = std::make_shared<CWLSurfaceResource>(); wrapper->root = source;
 g_pSeatManager->m_state.pointerFocus = source;
 // Reserved zero serial is skipped at wraparound; duplicate left presses do
 // not replace the original pair or emit another activation request.
 superClickSerial = UINT32_MAX;
 assert(press() && superClickGesture->serial == 1);
 auto count = g_pEventManager->events.size(); assert(press());
 assert(g_pEventManager->events.size() == count && release() && lastPhase() == "cancel");
 // Other plugin cancellation is respected. IPC cancellation is safe even if
 // an event callback replaces native gesture state after it is serialized.
 Event::SCallbackInfo cancelled{true};
 assert(!superClickButton({272,1},cancelled) && !superClickGesture);
 assert(press()); g_pEventManager->onPost = [] { superClickGesture.reset(); };
 assert(release() && !superClickGesture && lastPhase() == "release");
 g_pEventManager->onPost = {};
 // Right-button management has its own event stream and owns exactly its
 // physical pair. Releasing Super or an unrelated button never replays it.
 assert(resizePress() && superClickGesture->button==273 && resizePhase()=="press");
 assert(pointerReleasePending());g_pInputManager->modifiers=0;
 superClickMotion({390,250},true);assert(resizePhase()=="move");
 assert(!release() && superClickGesture && superClickGesture->button==273);
 assert(resizeRelease() && resizePhase()=="drag-release" && !pointerReleasePending());
 assert(!resizeRelease());g_pInputManager->modifiers=64;
 assert(resizePress());assert(!press() && superClickGesture->cancelled);
 assert(!release() && superClickGesture);assert(resizeRelease() && resizePhase()=="cancel");
 assert(resizePress());auto resizeCount=g_pEventManager->events.size();assert(resizePress());
 assert(g_pEventManager->events.size()==resizeCount && resizeRelease() && resizePhase()=="cancel");
 assert(resizePress());reloadPending=true;
 assert(resizeRelease() && resizePhase()=="cancel");reloadPending=false;
 // Input routing normally focuses the hidden source, not the Qt root. Only
 // a physical top/overlay hit at the active image may resolve that mismatch.
 auto monitor=std::make_shared<Monitor>();monitor->m_layerSurfaceLayers[3]={3};monitor->m_layerSurfaceLayers[2]={2};
 interaction.emplace();interaction->monitor=monitor;activeContentHit=true;
 g_pSeatManager->m_state.pointerFocus=alternate;
 assert(!resizePress());
 Desktop::ViewHitTester::surfaces[2]=source;
 assert(press() && interaction);
 superClickMotion({400,260},true);assert(lastPhase()=="move");
 assert(release() && lastPhase()=="drag-release" && interaction);
 assert(resizePress() && interaction && resizePhase()=="press");
 superClickMotion({400,260},true);assert(resizePhase()=="move");
 assert(resizeRelease() && resizePhase()=="drag-release" && interaction);
 interaction->buttons.insert(272);assert(!resizePress());interaction->buttons.clear();
 Desktop::ViewHitTester::surfaces[3]=alternate;assert(!resizePress());
 Desktop::ViewHitTester::surfaces[3].reset();Desktop::ViewHitTester::popup=alternate;assert(!resizePress());
 Desktop::ViewHitTester::popup.reset();interaction->monitor.reset();assert(!resizePress());
 interaction->monitor=monitor;activeContentHit=false;assert(!resizePress());
 // The pointer and keyboard may belong to different previews in Always mode.
 alwaysMonitor=monitor;
 assert(press());superClickMotion({400,260},true);assert(release() && lastPhase()=="drag-release");
 assert(resizePress() && resizeRelease());
 alwaysMonitor.reset();
 interaction.reset();Desktop::ViewHitTester::surfaces[2].reset();g_pSeatManager->m_state.pointerFocus=source;
 // Qt owns excluded management buttons across the asynchronous source-input
 // stop. Motion entering the old image must not steal that implicit grab.
 g_pInputManager->modifiers=0;interaction.emplace();activeManagementHit=true;
 Event::SCallbackInfo management;
 assert(managementButton({272,1},management) && !management.cancelled && managementButtons.size()==1);
 assert(pointerReleasePending());activeContentHit=true;
 Event::SCallbackInfo move;mouseMove({330,230},move);
 assert(routedMotion==0 && !move.cancelled);
 assert(managementButton({273,1},management) && managementButtons.size()==2);
 interaction.reset(); // Acknowledged stop does not release physical buttons.
 assert(pointerReleasePending() && managementButton({272,0},management));
 assert(pointerReleasePending() && managementButtons.size()==1 && !management.cancelled);
 assert(managementButton({273,0},management) && !pointerReleasePending());
 assert(!managementButton({272,0},management));
 // Existing source grabs, foreign layers, cancelled events, and reload never
 // become a new management grab; application drags still route normally.
 interaction.emplace();interaction->buttons.insert(272);
 assert(!managementButton({273,1},management));
 mouseMove({330,230},move);assert(routedMotion==1 && move.cancelled);
 interaction->buttons.clear();
 Event::SCallbackInfo suppressed{true};assert(!managementButton({272,1},suppressed));
 g_pSeatManager->m_state.pointerFocus=alternate;assert(!managementButton({272,1},management));
 g_pSeatManager->m_state.pointerFocus=source;
 reloadPending=true;assert(!managementButton({272,1},management));reloadPending=false;
 releasedButtons.insert(274);assert(pointerReleasePending() && !managementButton({272,1},management));releasedButtons.clear();
 assert(!pointerReleasePending());interaction.reset();
 layer->root.reset(); wrapper->owner.reset(); CWLSurface::current.reset();
}
'''


@unittest.skipUnless(shutil.which('c++'), 'Native Super-click routing requires a C++ compiler')
class SuperClickNativeTests(unittest.TestCase):
    def test_exact_layer_chord_pairing_cancellation_and_lifecycle(self):
        source = (ROOT/'native/preview.cpp').read_text()
        structure = re.search(r'^struct SuperClickGesture \{.*?^\};', source, re.M | re.S)[0]
        state = '\nstd::optional<SuperClickGesture> superClickGesture;\nuint32_t superClickSerial = 0;\nuint32_t resizeCursorSerial = 0;\nstd::string resizeCursorShape;\n'
        functions = ''.join(production_function(result, name)+'\n' for result, name in (
            ('void', 'postPreviewEvent'), ('bool', 'hasExclusiveKeyboardLayer'),
            ('bool', 'pointerReleasePending'), ('bool', 'superClickBlocked'), ('bool', 'superClickSurfaceValid'),
            ('SP<CWLSurfaceResource>', 'superClickSurface'), ('void', 'emitSuperClick'),
            ('void', 'clearResizeCursor'), ('bool', 'setResizeCursor'),
            ('void', 'cancelSuperClick'), ('void', 'superClickMotion'), ('bool', 'superClickButton'),
            ('bool', 'managementButton'), ('void', 'mouseMove')))
        with tempfile.TemporaryDirectory(prefix='stash-super-click-native-') as temporary:
            test_source, binary = Path(temporary)/'test.cpp', Path(temporary)/'test'
            test_source.write_text(PRELUDE+structure+state+functions+CALLER)
            compiled = subprocess.run(['c++', '-std=c++20', '-O1', '-g', '-fsanitize=address',
                                       '-fno-omit-frame-pointer', '-Wall', '-Wextra', '-Werror',
                                       str(test_source), '-o', str(binary)], capture_output=True, text=True, timeout=30)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10,
                                    env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0:halt_on_error=1'))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_cleanup_preserves_owned_management_and_super_pointer_focus(self):
        source = (ROOT/'native/preview.cpp').read_text()
        structure = re.search(r'^struct SuperClickGesture \{.*?^\};', source, re.M | re.S)[0]
        state = '\nstd::optional<SuperClickGesture> superClickGesture;\nuint32_t superClickSerial = 0;\nuint32_t resizeCursorSerial = 0;\nstd::string resizeCursorShape;\n'
        prelude = PRELUDE.replace('struct Input {', 'struct Input { int refocusCalls=0; std::function<void()> onRefocus; void refocus() {++refocusCalls;if(onRefocus) onRefocus();}')
        prelude = prelude.replace('struct Vector2D {', 'template<class T> bool operator==(const WP<T>& first,const SP<T>& second) {return first.lock()==second;}\nstruct Vector2D {')
        prelude = prelude.replace('struct Layout { Drag drag;', 'struct Layout { void endDragTarget() {} Drag drag;')
        prelude = prelude.replace('struct Interaction {', 'struct Window {void* layoutTarget() {return this;}};\nstruct Identity {std::string id="source";WP<Window> window;};\nstruct Interaction {Identity identity;WP<CWLSurfaceResource> grab;Vector2D lastLocal;')
        prelude = prelude.replace('void endInteraction(const std::string&) {interaction.reset();}', 'void endInteraction(const std::string&,bool refocus=true);\nbool changingKeyboardFocus=false;int keyboardRestores=0,dragCancels=0;\nstd::function<void()> onCancelSourceDrag;\nvoid cancelSourceDrag(const std::string& id) {assert(id=="source");assert(endingInteraction && changingKeyboardFocus);++dragCancels;if(onCancelSourceDrag) onCancelSourceDrag();}\nvoid dismissPopups(const Identity&) {}\nvoid clearConstrainedFullscreen(const std::string&) {}\nvoid rememberEnd(const std::string&,const std::string&,const std::string&,Interaction*) {}\nvoid restoreKeyboard(Interaction&,bool) {++keyboardRestores;}')
        functions = ''.join(production_function(result, name)+'\n' for result, name in (
            ('void', 'postPreviewEvent'), ('bool', 'hasExclusiveKeyboardLayer'),
            ('bool', 'pointerReleasePending'), ('bool', 'superClickBlocked'), ('bool', 'superClickSurfaceValid'),
            ('SP<CWLSurfaceResource>', 'superClickSurface'), ('void', 'emitSuperClick'),
            ('void', 'clearResizeCursor'), ('bool', 'setResizeCursor'),
            ('void', 'cancelSuperClick'), ('void', 'superClickMotion'), ('bool', 'superClickButton'),
            ('bool', 'managementButton'), ('void', 'mouseMove'), ('void', 'endInteraction')))
        caller = r"""
int main() {
 using namespace Desktop::View;
 auto source=std::make_shared<CWLSurfaceResource>();auto wrapper=std::make_shared<CWLSurface>();
 auto layer=std::make_shared<CLayerSurface>();wrapper->root=source;wrapper->owner=layer;layer->root=wrapper;
 CWLSurface::current=wrapper;g_pSeatManager->m_state.pointerFocus=source;
 g_pInputManager->onRefocus=[] {Event::SCallbackInfo info;mouseMove({340,240},info);};
 interaction.emplace();Event::SCallbackInfo press;
 assert(superClickButton({272,1},press));assert(superClickGesture);
 endInteraction("preview-resize",true);
 assert(!interaction && !endingInteraction && !changingKeyboardFocus && keyboardRestores==1);
 assert(g_pInputManager->refocusCalls==0 && superClickGesture && !superClickGesture->cancelled);
 Event::SCallbackInfo release;assert(superClickButton({272,0},release));
 // The right-button shortcut starts inside active application content. Its
 // acknowledged source-input stop must keep the physical resize stream alive.
 interaction.emplace();activeContentHit=true;Event::SCallbackInfo rightPress;
 assert(superClickButton({273,1},rightPress) && superClickGesture->button==273);
 endInteraction("preview-resize",true);
 assert(g_pInputManager->refocusCalls==0 && keyboardRestores==2 && superClickGesture && !superClickGesture->cancelled);
 Event::SCallbackInfo rightMove;mouseMove({360,260},rightMove);
 assert(superClickGesture && !superClickGesture->cancelled && !rightMove.cancelled && routedMotion==0);
 Event::SCallbackInfo rightRelease;assert(superClickButton({273,0},rightRelease));
 assert(!pointerReleasePending());activeContentHit=false;
 g_pInputManager->modifiers=0;interaction.emplace();activeManagementHit=true;
 Event::SCallbackInfo management;assert(managementButton({272,1},management));
 endInteraction("preview-resize",true);
 assert(g_pInputManager->refocusCalls==0 && keyboardRestores==3 && managementButtons.size()==1);
 assert(g_pSeatManager->m_state.pointerFocus.lock()==source);
 activeContentHit=true;Event::SCallbackInfo move;mouseMove({340,240},move);
 assert(!move.cancelled && routedMotion==0);
 assert(managementButton({272,0},management) && !pointerReleasePending());
 interaction.emplace();endInteraction("stopped",true);
 assert(g_pInputManager->refocusCalls==1 && keyboardRestores==4);
 // Aborting a real source DND simulates input synchronously. Both teardown
 // guards must already be set, or a lease-expiry callback can recursively
 // release the interaction before the outer cleanup uses its identity.
 int reentrantCancels=0;
 onCancelSourceDrag=[&] {
  assert(endingInteraction && changingKeyboardFocus && interaction);
  ++reentrantCancels;
  auto owner=interaction->owner;
  Event::SCallbackInfo motion;mouseMove({345,245},motion);
  assert(!motion.cancelled && routedMotion==0);
  endInteraction("expired-reentrant",false);
  assert(interaction && interaction->owner==owner);
 };
 activeContentHit=true;interaction.emplace();endInteraction("expired",false);
 assert(!interaction && !endingInteraction && !changingKeyboardFocus);
 assert(reentrantCancels==1 && dragCancels==5 && keyboardRestores==5);
 assert(g_pInputManager->refocusCalls==1 && !pointerReleasePending());
 onCancelSourceDrag={};activeContentHit=false;
 layer->root.reset();wrapper->owner.reset();CWLSurface::current.reset();
}
"""
        with tempfile.TemporaryDirectory(prefix='stash-management-cleanup-native-') as temporary:
            test_source,binary=Path(temporary)/'test.cpp',Path(temporary)/'test'
            test_source.write_text(prelude+structure+state+functions+caller)
            compiled=subprocess.run(['c++','-std=c++20','-O1','-g','-fsanitize=address','-fno-omit-frame-pointer',
                                     '-Wall','-Wextra','-Werror',str(test_source),'-o',str(binary)],
                                    capture_output=True,text=True,timeout=30)
            self.assertEqual(compiled.returncode,0,compiled.stderr)
            result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=10,
                                  env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1'))
            self.assertEqual(result.returncode,0,result.stderr)


    def test_confirmed_resize_cursor_ownership_pairing_and_cleanup(self):
        source=(ROOT/'native/preview.cpp').read_text()
        structure=re.search(r'^struct SuperClickGesture \{.*?^\};',source,re.M|re.S)[0]
        state='\nstd::optional<SuperClickGesture> superClickGesture;\nuint32_t superClickSerial=0,resizeCursorSerial=0;\nstd::string resizeCursorShape;\n'
        functions='\n'.join(production_function(result,name) for result,name in (
            ('void','postPreviewEvent'),('bool','hasExclusiveKeyboardLayer'),
            ('bool','superClickBlocked'),('bool','superClickSurfaceValid'),
            ('SP<CWLSurfaceResource>','superClickSurface'),
            ('void','emitSuperClick'),('void','clearResizeCursor'),('bool','setResizeCursor'),
            ('void','cancelSuperClick'),('void','superClickMotion'),('bool','superClickButton'),
            ('void','mouseMove')))
        caller=r"""
int main(){
 using namespace Desktop::View;
 using namespace Pointer::Cursor;
 auto source=std::make_shared<CWLSurfaceResource>();auto wrapper=std::make_shared<CWLSurface>();
 auto layer=std::make_shared<CLayerSurface>();wrapper->root=source;wrapper->owner=layer;layer->root=wrapper;
 CWLSurface::current=wrapper;g_pSeatManager->m_state.pointerFocus=source;
 auto other=std::make_shared<CWLSurfaceResource>();
 auto press=[](uint32_t button){Event::SCallbackInfo info;assert(superClickButton({button,1},info) && info.cancelled);return superClickGesture->serial;};
 auto release=[](uint32_t button){Event::SCallbackInfo info;assert(superClickButton({button,0},info) && info.cancelled);};
 overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE]="foreign-edge";
 overrideController->values[CURSOR_OVERRIDE_DND]="foreign-dnd";
 overrideController->values[CURSOR_OVERRIDE_SPECIAL_ACTION]="foreign-special";
 clearResizeCursor();assert(overrideController->unsets==0 && overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE]=="foreign-edge");
 for(uint32_t button:{272U,273U}){
  for(const auto& corner:{"top-left","top-right","bottom-left","bottom-right"}){
   const std::string expected=std::string(corner)=="top-left" || std::string(corner)=="bottom-right" ? "nwse-resize" : "nesw-resize";
   g_pInputManager->modifiers=64;g_pSeatManager->m_state.pointerFocus=source;
   const auto serial=press(button);const auto sets=overrideController->sets;
   assert(resizeCursorSerial==0 && !setResizeCursor(serial+1,corner));
   assert(!setResizeCursor(serial,"left") && overrideController->sets==sets);
   assert(setResizeCursor(serial,corner) && resizeCursorSerial==serial && resizeCursorShape==expected);
   assert(overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE]==expected);
   assert(setResizeCursor(serial,corner) && overrideController->sets==sets+1);
   assert(!setResizeCursor(serial,expected=="nwse-resize" ? "top-right" : "top-left"));
   // Native motion continues outside the previous input mask, while normal
   // compositor edge-hover handling is suppressed for this accepted resize.
   g_pSeatManager->m_state.pointerFocus=other;Event::SCallbackInfo motion;
   mouseMove({450,350},motion);assert(motion.cancelled && resizeCursorSerial==serial);
   g_pInputManager->modifiers=0;release(button);
   assert(!superClickGesture && resizeCursorSerial==0 && resizeCursorShape.empty());
   assert(overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE].empty());
   assert(overrideController->values[CURSOR_OVERRIDE_DND]=="foreign-dnd");
   assert(overrideController->values[CURSOR_OVERRIDE_SPECIAL_ACTION]=="foreign-special");
   assert(!setResizeCursor(serial,corner));
  }
 }
 // A queued setter may run after frontend cancellation but before the physical
 // release. Declining the live serial prevents that stale process reviving it.
 g_pInputManager->modifiers=64;g_pSeatManager->m_state.pointerFocus=source;
 auto move=press(272);assert(setResizeCursor(move,"move") && resizeCursorShape=="grabbing");release(272);
 auto serial=press(273);assert(!setResizeCursor(serial,"move"));overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE]="foreign-edge";
 const auto unsets=overrideController->unsets;
 assert(setResizeCursor(serial,"") && !setResizeCursor(serial,"bottom-right"));
 assert(overrideController->unsets==unsets && overrideController->values[CURSOR_OVERRIDE_WINDOW_EDGE]=="foreign-edge");
 release(273);
 serial=press(273);assert(setResizeCursor(serial,"bottom-right"));
 assert(setResizeCursor(serial,"") && !setResizeCursor(serial,"bottom-right") && resizeCursorSerial==0);
 release(273);
 const auto old=serial;serial=press(273);assert(setResizeCursor(serial,"top-right"));
 assert(!setResizeCursor(old,"") && resizeCursorSerial==serial);
 cancelSuperClick();assert(superClickGesture && superClickGesture->cancelled && resizeCursorSerial==0);
 assert(!setResizeCursor(serial,"top-right"));release(273);
 // Every lifecycle rejection clears immediately while retaining its matching
 // release filter. No other cursor override group is touched.
 for(int reason=0;reason<6;++reason){
  g_pSeatManager->m_state.pointerFocus=source;serial=press(273);assert(setResizeCursor(serial,"top-left"));
  if(reason==0)reloadPending=true;
  if(reason==1)g_pSessionLockManager->locked=true;
  if(reason==2)source->m_mapped=false;
  if(reason==3)g_pInputManager->constrained=true;
  if(reason==4)g_pInputManager->m_exclusiveLSes.push_back(1);
  if(reason==5)g_layoutManager->drag.dragging=true;
  superClickMotion({500,350},true);
  assert(superClickGesture && superClickGesture->cancelled && resizeCursorSerial==0);
  assert(!setResizeCursor(serial,"top-left"));release(273);
  reloadPending=false;g_pSessionLockManager->locked=false;source->m_mapped=true;
  g_pInputManager->constrained=false;g_pInputManager->m_exclusiveLSes.clear();g_layoutManager->drag.dragging=false;
 }
 // Override notifications can be reentrant; cancellation during the setter
 // must not leave ownership behind or report a still-active cursor.
 g_pSeatManager->m_state.pointerFocus=source;serial=press(272);
 overrideController->onSet=[] {cancelSuperClick();};
 assert(!setResizeCursor(serial,"bottom-left") && resizeCursorSerial==0);
 overrideController->onSet={};release(272);
 assert(overrideController->values[CURSOR_OVERRIDE_DND]=="foreign-dnd");
 assert(overrideController->values[CURSOR_OVERRIDE_SPECIAL_ACTION]=="foreign-special");
 assert(resizeCursorShape.empty());
 layer->root.reset();wrapper->owner.reset();CWLSurface::current.reset();
}
"""
        with tempfile.TemporaryDirectory(prefix='stash-resize-cursor-native-') as temporary:
            test_source=Path(temporary)/'test.cpp';binary=Path(temporary)/'test'
            test_source.write_text(PRELUDE+structure+state+functions+caller)
            compiled=subprocess.run(['c++','-std=c++20','-O1','-g','-fsanitize=address','-fno-omit-frame-pointer',
                                     '-Wall','-Wextra','-Werror',str(test_source),'-o',str(binary)],
                                    capture_output=True,text=True,timeout=40)
            self.assertEqual(compiled.returncode,0,compiled.stderr)
            result=subprocess.run([str(binary)],capture_output=True,text=True,timeout=10,
                                  env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1'))
            self.assertEqual(result.returncode,0,result.stderr)



if __name__ == '__main__':
    unittest.main()
