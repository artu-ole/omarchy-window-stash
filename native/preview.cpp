// SPDX-License-Identifier: AGPL-3.0-only
// Optional, session-local bridge for live captures of parked windows.
#include <hyprland/src/plugins/PluginAPI.hpp>
#include <hyprland/src/config/shared/actions/ConfigActions.hpp>
#if __has_include(<hyprland/src/desktop/view/window/Window.hpp>)
#define STASH_HYPRLAND_057 1
#include <hyprland/src/desktop/view/window/Window.hpp>
#include <hyprland/src/desktop/view/window/WindowMetadata.hpp>
#include <hyprland/src/workspace/HLWorkspace.hpp>
#include <hyprland/src/keybinds/Manager.hpp>
#include <hyprland/src/ipc/s2/S2.hpp>
#else
#define STASH_HYPRLAND_057 0
#include <hyprland/src/desktop/Workspace.hpp>
#include <hyprland/src/desktop/view/Window.hpp>
#include <hyprland/src/managers/KeybindManager.hpp>
#include <hyprland/src/managers/EventManager.hpp>
#endif
#include <hyprland/src/desktop/state/WindowState.hpp>
#include <hyprland/src/desktop/state/FocusState.hpp>
#include <hyprland/src/desktop/state/GlobalWindowController.hpp>
#include <hyprland/src/desktop/state/ViewState.hpp>
#include <hyprland/src/desktop/view/LayerSurface.hpp>
#include <hyprland/src/desktop/view/WLSurface.hpp>
#include <hyprland/src/desktop/view/Popup.hpp>
#include <hyprland/src/event/EventBus.hpp>
#include <hyprland/src/managers/SeatManager.hpp>
#include <hyprland/src/managers/XWaylandManager.hpp>
#include <hyprland/src/managers/fullscreen/FullscreenController.hpp>
#include <hyprland/src/layout/LayoutManager.hpp>
#include <hyprland/src/managers/SessionLockManager.hpp>
#include <hyprland/src/managers/input/InputManager.hpp>
#include <hyprland/src/managers/eventLoop/EventLoopManager.hpp>
#include <hyprland/src/managers/screenshare/ScreenshareManager.hpp>
#include <hyprland/src/output/Monitor.hpp>
#include <hyprland/src/protocols/XDGShell.hpp>
#include <hyprland/src/protocols/PointerConstraints.hpp>
#include <hyprland/src/protocols/core/Compositor.hpp>
#include <hyprland/src/protocols/core/DataDevice.hpp>
#include <hyprland/src/pointer/cursor/CursorShapeOverrideController.hpp>
#include <hyprland/src/render/Renderer.hpp>
#include <hyprland/src/state/MonitorState.hpp>
#include <xkbcommon/xkbcommon-keysyms.h>

extern "C" {
#include <lua.h>
}

#include <charconv>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <deque>
#include <format>
#include <dlfcn.h>
#include <limits>
#include <optional>
#include <any>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

#include "window_access.hpp"

#ifndef STASH_BRIDGE_VERSION
#define STASH_BRIDGE_VERSION "development"
#endif
#ifndef STASH_BRIDGE_FINGERPRINT
#define STASH_BRIDGE_FINGERPRINT "development"
#endif

namespace {
using Desktop::View::CWindow;
using Clock = std::chrono::steady_clock;
constexpr auto LEASE_TIME = std::chrono::milliseconds(2500);
constexpr auto HANDOFF_TIME = std::chrono::seconds(5);
constexpr auto FRAME_TIME = std::chrono::nanoseconds(1'000'000'000 / 15);
enum class FrameRate { Monitor, Uncapped, Fps30 = 30, Fps60 = 60 };
constexpr auto WORKSPACE = "special:window-stash";
constexpr auto LUA_NAMESPACE = "window_stash_preview";
constexpr size_t MAX_OWNERS = 32;
constexpr size_t MAX_WINDOWS = 256;
constexpr unsigned POINTER_ACTIVATION_CREDITS = 2;

struct Identity {
    std::string id;
    std::string tag;
    uintptr_t address = 0;
    pid_t pid = 0;
    uint64_t stable = 0;
    PHLWINDOWREF window;
    bool adaptive = false;
};
struct SourceGeometry {
    bool ready = false;
    bool xwayland = false;
    Vector2D size{};
    Vector2D configured{};
    Vector2D surface{};
    std::string reason;
};
struct Lease {
    Clock::time_point expires;
    std::vector<Identity> windows;
};
struct DragTarget {
    std::optional<Identity> identity;
    PHLMONITORREF monitor;
    CBox bounds;
    CBox rect;
    std::vector<CBox> excluded;
    uint32_t order = 0;
    bool eligible = false;
    bool stackable = false;
};
struct InputPolicy {
    bool keyboard = false;
    bool constrainFullscreen = true;
    FrameRate fps = FrameRate::Monitor;
    xkb_keysym_t exitSymbol = XKB_KEY_NoSymbol;
    uint32_t exitModifiers = 0;
    bool followPointer = false;
    bool operator==(const InputPolicy&) const = default;
};
struct PreviewRaise {
    uint64_t revision;
    std::string id;
    PHLMONITORREF monitor;
};
struct DragTargetLease {
    Clock::time_point expires;
    std::vector<DragTarget> targets;
    std::optional<InputPolicy> always = std::nullopt;
    bool tracksStack = false;
    std::vector<PreviewRaise> pendingRaises;
};
struct DragDestination {
    Identity identity;
    CBox rect;
    std::string owner;
    WP<CWLSurfaceResource> surface;
};
struct DragFeedback {
    Identity identity;
    Clock::time_point expires;
    std::string owner;
};
struct DesktopFullscreenRequest {
    std::optional<Fullscreen::eFullscreenMode> internal;
    std::optional<Fullscreen::eFullscreenMode> client;
    std::optional<bool> layoutAware;
    Fullscreen::eFullscreenMode originalClient = Fullscreen::FSMODE_NONE;
};
struct Interaction {
    std::string owner;
    std::string sceneOwner;
    Identity identity;
    CBox rect;
    std::vector<CBox> excludeRects;
    PHLMONITORREF monitor;
    Clock::time_point expires;
    FrameRate fps = FrameRate::Monitor;
    CHyprSignalListener outputFrame;
    Clock::time_point lastOutputFrame{};
    Clock::time_point lastCapture{};
    Clock::time_point lastSynthetic{};
    WP<CWLSurfaceResource> grab;
    Vector2D grabOffset;
    Vector2D lastLocal;
    std::set<uint32_t> buttons;
    uint64_t motionEvents = 0;
    uint64_t buttonEvents = 0;
    uint64_t axisEvents = 0;
    Vector2D lastGlobal;
    double lastAxisDelta = 0;
    int32_t lastAxisDiscrete = 0;
    int lastAxisSource = 0;
    bool keyboard = false;
    bool keyboardFocused = false;
    bool followPointer = false;
    PHLWINDOWREF previousWindow;
    WP<CWLSurfaceResource> previousSurface;
    WP<CWLSurfaceResource> keyboardSurface;
    WP<CWLSurfaceResource> lastOwnedKeyboardSurface;
    std::set<uint32_t> keys;
    uint64_t keyEvents = 0;
    xkb_keysym_t exitSymbol = XKB_KEY_NoSymbol;
    uint32_t exitModifiers = 0;
    std::vector<Identity> pendingChildren;
    std::set<uint64_t> initialWindows;
    bool constrainFullscreen = true;
    Clock::time_point pointerActivationDeadline{};
    unsigned pointerActivationAllowance = 0;
    std::string activationOrigin;
    uint64_t clientActivationEvents = 0;
    uint64_t keyboardActivationAcknowledgements = 0;
    uint64_t pointerActivationAcknowledgements = 0;
    uint64_t fullscreenActivationAcknowledgements = 0;
    std::optional<DesktopFullscreenRequest> desktopFullscreen;
};
struct ConstrainedFullscreen {
    Identity identity;
    Fullscreen::eFullscreenMode originalClient = Fullscreen::FSMODE_NONE;
    Fullscreen::eFullscreenMode client = Fullscreen::FSMODE_NONE;
    Clock::time_point restoreRequested{};
};
enum class FullscreenResize { None, Exit, Nudge, Restore };
struct FullscreenTransition {
    Identity identity;
    Fullscreen::eFullscreenMode client = Fullscreen::FSMODE_NONE;
    Clock::time_point expires;
    Clock::time_point restoreRequested;
    unsigned activationAllowance = 1;
    bool waitingAck = false;
    uint32_t configureSerial = 0;
    bool maximizeFollowupHandled = false;
    CHyprSignalListener ackListener{};
    FullscreenResize resize = FullscreenResize::None;
    Vector2D clientSize{};
    Vector2D windowSize{};
};
struct EndedInteraction {
    std::string owner;
    std::string sceneOwner;
    std::string monitor;
    std::string id;
    std::string reason;
    Identity source;
    std::vector<Identity> children;
    std::set<uint64_t> initialWindows;
    PHLWINDOWREF previousWindow;
    WP<CWLSurfaceResource> previousSurface;
    bool restoreRequested = false;
    bool handedOff = false;
    bool constrainFullscreen = true;
    std::string activationOrigin;
    unsigned pointerActivationAllowance = 0;
    int64_t pointerActivationRemainingMs = 0;
    uint64_t clientActivationEvents = 0;
    uint64_t keyboardActivationAcknowledgements = 0;
    uint64_t pointerActivationAcknowledgements = 0;
    uint64_t fullscreenActivationAcknowledgements = 0;
    std::optional<DesktopFullscreenRequest> desktopFullscreen;
    Clock::time_point handoffDeadline;
};

HANDLE handle = nullptr;
CFunctionHook* suspendHook = nullptr;
CFunctionHook* focusWindowHook = nullptr;
CFunctionHook* focusSurfaceHook = nullptr;
CFunctionHook* keyboardSendHook = nullptr;
CFunctionHook* keybindHook = nullptr;
CFunctionHook* renderWindowHook = nullptr;
CFunctionHook* popupVisibleHook = nullptr;
CFunctionHook* popupPositionHook = nullptr;
CFunctionHook* rawFocusHook = nullptr;
CFunctionHook* dispatchFocusHook = nullptr;
CFunctionHook* windowActivateHook = nullptr;
CFunctionHook* warpCursorHook = nullptr;
CFunctionHook* constraintActivateHook = nullptr;
CFunctionHook* fullscreenModeHook = nullptr;
CFunctionHook* fullscreenActionHook = nullptr;
CFunctionHook* moveWorkspaceHook = nullptr;
CFunctionHook* dragFocusHook = nullptr;
CFunctionHook* dragEnterHook = nullptr;
CFunctionHook* dragMotionHook = nullptr;
CFunctionHook* dragStartHook = nullptr;
CFunctionHook* dragFinishHook = nullptr;
bool dragDropSupported = false;
std::string dragDropError;
std::unordered_map<std::string, DragTargetLease> dragTargetOwners;
std::optional<DragDestination> dragDestination;
std::optional<Identity> dragSource;
std::optional<DragFeedback> dragFeedback;
bool dragObserved = false;
bool cancellingDrag = false;
bool startingDrag = false;
bool dragPreviewUsed = false;
uint32_t dragTargetRevision = 0;
uint32_t dragDropRevision = 0;
void* clientFullscreenFunction = nullptr;
bool constrainedFullscreenSupported = false;
std::string fullscreenError;
std::unordered_map<std::string, ConstrainedFullscreen> fullscreenWindows;
std::unordered_map<std::string, FullscreenTransition> fullscreenTransitions;
bool handoffSupported = false;
bool endingInteraction = false;
bool reloadPending = false;
std::string modulePath;
bool popupsSupported = false;
#if !STASH_HYPRLAND_057
CWindow* captureWindow = nullptr;
#endif
uint64_t popupFrames = 0;
bool keyboardSupported = false;
bool changingKeyboardFocus = false;
std::string keyboardError;
SP<CEventLoopTimer> frameTimer, interactionTimer;
Clock::time_point interactionDeadline{};
Clock::duration interactionInterval{};
std::unordered_map<std::string, Lease> owners;
std::unordered_map<CWindow*, Identity> active;
uint64_t frames = 0;
uint64_t preventedSuspends = 0;
auto frameInterval = FRAME_TIME;
std::optional<Interaction> interaction;
std::deque<EndedInteraction> endedInteractions;
struct HoverTarget {
    std::string owner;
    Identity identity;
    PHLMONITORREF monitor;
};
std::optional<HoverTarget> alwaysHover;
struct YieldedKeyboardFocus {
    std::string owner;
    std::string id;
    PHLMONITORREF monitor;
    CBox rect;
};
std::optional<YieldedKeyboardFocus> yieldedHoverFocus;
struct PendingHoverEntry {
    std::string owner;
    std::string id;
    Vector2D position;
};
std::optional<PendingHoverEntry> pendingHoverEntry;
std::optional<Vector2D> routedPointer;
uint64_t alwaysRevision = 0;
uint64_t raiseRevision = 0;
uint64_t alwaysSession = 0;
std::set<uint32_t> ordinaryButtons;
std::set<uint32_t> releasedButtons;
// These presses were delivered normally to Qt management controls. Preserve
// their compositor implicit grab until every physical release, even after the
// application-input owner has acknowledged stopping.
std::set<uint32_t> managementButtons;
struct SuperClickGesture {
    uint32_t serial = 0;
    WP<CWLSurfaceResource> surface;
    Vector2D position;
    double maximumDisplacement = 0;
    bool cancelled = false;
    bool clickCancelled = false;
    uint32_t button = 272;
    bool resizeCursorDeclined = false;
};
std::optional<SuperClickGesture> superClickGesture;
uint32_t superClickSerial = 0;
uint32_t resizeCursorSerial = 0;
std::string resizeCursorShape;
bool pointerReleasePending() {
    return !releasedButtons.empty() || !managementButtons.empty() || superClickGesture.has_value();
}
CHyprSignalListener mouseMoveListener, mouseButtonListener, mouseAxisListener, lockListener, monitorListener, workspaceListener;
CHyprSignalListener superClickFocusListener;
CHyprSignalListener keyboardFocusListener, keyboardEventListener;
CHyprSignalListener windowOpenListener, fullscreenListener;
struct ReleasedKey {
    Identity identity;
    WP<CWLSurfaceResource> surface;
};
std::unordered_map<uint32_t, ReleasedKey> releasedKeys;
std::optional<ReleasedKey> releaseTarget;

bool validateInteraction();
void endInteraction(const std::string& reason, bool refocus = true);
void retryPendingHover();
void interactionDetails(lua_State* state, const std::string& owner = "");
void restoreKeyboard(Interaction& previous, bool refocus);
void acquireKeyboard();
bool restoreReason(const std::string& reason);
void dismissPopups(const Identity& identity);
void restoreVisibleFocus(const PHLWINDOWREF& previousWindow, const WP<CWLSurfaceResource>& previousSurface);
void requestRestore(const std::string& reason, const PHLWINDOW& child = nullptr);
bool grabbedPopupOutside(const PHLWINDOW& window);
bool sourceHasConstraint(const Identity& identity);
PHLWINDOW keyboardWindow();
bool contentHit(const Vector2D& global);
bool clearConstrainedFullscreen(std::string id);
void clearAllConstrainedFullscreen();
void synchronizeConstrainedFullscreen();
void synchronizeDrag();
void cancelPreviewDrag();
void cancelSourceDrag(const std::string& id);
bool consumeDragActivation(const PHLWINDOW& candidate, bool explicitFocus);
void synchronize();
SourceGeometry sourceGeometryDetails(const Identity& identity, bool snapResize = false);
bool superClickSurfaceValid(const SP<CWLSurfaceResource>& surface);

bool currentOwner(const std::string& owner) {
    return interaction && interaction->owner == owner && !endingInteraction;
}

bool hexadecimal(const std::string& text, size_t length) {
    return text.size() == length && text.find_first_not_of("0123456789abcdefABCDEF") == std::string::npos;
}

uint64_t integerHex(const std::string& text) {
    auto value = text.starts_with("0x") ? text.substr(2) : text;
    if (value.empty() || value.size() > 16 || !hexadecimal(value, value.size()))
        throw std::invalid_argument("Invalid hexadecimal identity");
    uint64_t result = 0;
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), result, 16);
    if (parsed.ec != std::errc{} || !result)
        throw std::invalid_argument("Invalid hexadecimal identity");
    return result;
}

std::string stringAt(lua_State* state, int index) {
    if (lua_type(state, index) != LUA_TSTRING)
        throw std::invalid_argument("Expected an identity string");
    size_t size = 0;
    const char* data = lua_tolstring(state, index, &size);
    if (size > 128)
        throw std::invalid_argument("Identity string is too long");
    return std::string(data, size);
}

std::string stringField(lua_State* state, int table, const char* field) {
    const int index = lua_absindex(state, table);
    lua_pushstring(state, field);
    lua_rawget(state, index);
    auto result = stringAt(state, -1);
    lua_pop(state, 1);
    return result;
}

bool sameWindow(const Identity& identity, CWindow* window, bool parked) {
    if (!window || !BridgeView::mappedWindow(window) || reinterpret_cast<uintptr_t>(window) != identity.address
        || BridgeView::pid(window) != identity.pid || BridgeView::stableId(window) != identity.stable)
        return false;
    if (!parked)
        return true;
    return window->m_workspace && BridgeView::workspaceAddress(window->m_workspace) == WORKSPACE
        && window->m_ruleApplicator->m_tagKeeper.isTagged(identity.tag, true);
}

bool fullscreenTarget(const PHLWINDOW& window) {
    if (!constrainedFullscreenSupported || reloadPending || !window)
        return false;
    if (interaction && !endingInteraction && interaction->constrainFullscreen
        && sameWindow(interaction->identity, window.get(), true)
        && !window->m_ruleApplicator->noScreenShare().valueOrDefault())
        return true;
    return std::any_of(fullscreenWindows.begin(), fullscreenWindows.end(), [&](const auto& item) {
        return sameWindow(item.second.identity, window.get(), true)
            && !window->m_ruleApplicator->noScreenShare().valueOrDefault();
    });
}

void trackFullscreenConfigure(const std::string& id, const PHLWINDOW& window) {
    const auto found = fullscreenTransitions.find(id);
    if (found == fullscreenTransitions.end() || !BridgeView::xdgSurface(window))
        return;
    const auto identity = found->second.identity;
    const auto serial = BridgeView::xdgSurface(window)->scheduleConfigure();
    found->second.waitingAck = true;
    found->second.configureSerial = serial;
    found->second.ackListener = BridgeView::xdgSurface(window)->m_events.ack.listen([id, identity, serial](uint32_t acknowledged) {
        const auto current = fullscreenTransitions.find(id);
        if (current == fullscreenTransitions.end() || !current->second.waitingAck || current->second.configureSerial != serial
            || current->second.identity.stable != identity.stable || current->second.identity.address != identity.address
            || static_cast<int32_t>(acknowledged - serial) < 0)
            return;
        current->second.waitingAck = false;
        current->second.expires = Clock::now() + std::chrono::seconds(1);
    });
}

void cancelFullscreenResize(const PHLWINDOW& window) {
    const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return item.second.resize != FullscreenResize::None && sameWindow(item.second.identity, window.get(), false);
    });
    if (found == fullscreenTransitions.end())
        return;
    const auto id = found->first;
    found->second.resize = FullscreenResize::None;
    // Public workspace moves or a new fullscreen request own the next size.
    // Reassert the compositor's ordinary size before relinquishing our nudge.
    window->sendWindowSize(true);
    trackFullscreenConfigure(id, window);
}

void synchronizeFullscreenResizes() {
    std::vector<std::string> ids;
    for (const auto& [id, value] : fullscreenTransitions)
        if (value.resize != FullscreenResize::None)
            ids.push_back(id);
    for (const auto& id : ids) {
        const auto found = fullscreenTransitions.find(id);
        if (found == fullscreenTransitions.end())
            continue;
        const auto identity = found->second.identity;
        const auto windowSize = found->second.windowSize;
        const auto clientSize = found->second.clientSize;
        const auto phase = found->second.resize;
        const auto window = identity.window.lock();
        if (!window || !sameWindow(identity, window.get(), false))
            continue;
        if (!sameWindow(identity, window.get(), true)) {
            // A removed stash tag relinquishes ownership, but this exact
            // original window must not retain our temporary client height.
            cancelFullscreenResize(window);
            continue;
        }
        if (found->second.waitingAck || !BridgeView::xdgSurface(window) || !BridgeView::xdgSurface(window)->m_toplevel)
            continue;
        if (window->sizeAnimation()->goal() != windowSize) {
            cancelFullscreenResize(window);
            continue;
        }
        if (phase == FullscreenResize::Restore) {
            found->second.resize = FullscreenResize::None;
            continue;
        }
        const bool nudge = phase == FullscreenResize::Exit;
        found->second.resize = nudge ? FullscreenResize::Nudge : FullscreenResize::Restore;
        // Chromium expects a content resize when leaving tab fullscreen and
        // otherwise defers its renderer's exit indefinitely at identical bounds.
        // A single acknowledged client-only height step supplies that resize;
        // compositor geometry, source width and the miniature remain unchanged.
        BridgeView::xdgSurface(window)->m_toplevel->setSize(clientSize + Vector2D{0.0, nudge ? 1.0 : 0.0});
        trackFullscreenConfigure(id, window);
    }
}

void setClientFullscreen(const PHLWINDOW& window, Fullscreen::eFullscreenMode mode) {
    using Original = void (*)(Fullscreen::CFullscreenController*, PHLWINDOW, Fullscreen::eFullscreenMode, bool);
    const auto previous = Fullscreen::controller()->getFullscreenModes(window).client;
    if (mode == Fullscreen::FSMODE_FULLSCREEN)
        cancelFullscreenResize(window);
    if (previous != mode && previous != Fullscreen::FSMODE_FULLSCREEN && mode == Fullscreen::FSMODE_MAXIMIZED) {
        const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
            return item.second.client != Fullscreen::FSMODE_FULLSCREEN && !item.second.maximizeFollowupHandled
                && (item.second.waitingAck || item.second.expires > Clock::now())
                && sameWindow(item.second.identity, window.get(), true);
        });
        if (found != fullscreenTransitions.end()) {
            // Chromium restores its pre-fullscreen maximized client state in
            // a following request. Track that one configure as the same exit,
            // without letting further state traffic renew this grace forever.
            found->second.client = mode;
            found->second.maximizeFollowupHandled = true;
            found->second.activationAllowance = 1;
        }
    }
    if (previous != mode && (previous == Fullscreen::FSMODE_FULLSCREEN || mode == Fullscreen::FSMODE_FULLSCREEN)
        && interaction && !endingInteraction && !reloadPending && interaction->constrainFullscreen
        && sameWindow(interaction->identity, window.get(), true)
        && (keyboardWindow() == window || contentHit(g_pInputManager->getMouseCoordsInternal()))) {
        // Browser fullscreen entry/exit can issue a new xdg-activation token.
        // Attribute one acknowledgement to this exact, recent input transition;
        // never grant a lasting activation exemption to a passive miniature.
        std::erase_if(fullscreenTransitions, [](const auto& item) {
            return !item.second.waitingAck && item.second.resize == FullscreenResize::None && item.second.expires <= Clock::now();
        });
        if (fullscreenTransitions.size() < MAX_WINDOWS || fullscreenTransitions.contains(interaction->identity.id))
            fullscreenTransitions[interaction->identity.id] = {interaction->identity, mode, Clock::now() + std::chrono::seconds(1), {}, 1};
    }
    // Call only the client-state setter. The public setter synchronizes client
    // and internal modes by default, resizing/recentering even when given NONE.
    reinterpret_cast<Original>(clientFullscreenFunction)(Fullscreen::controller().get(), window, mode, false);
    if (previous != mode)
        window->m_ruleApplicator->propertiesChanged(Desktop::Rule::RULE_PROP_FULLSCREENSTATE_CLIENT);
    window->sendWindowSize(true);
    if (BridgeView::xdgSurface(window) && BridgeView::xdgSurface(window)->m_toplevel)
        BridgeView::xdgSurface(window)->m_toplevel->setMaximized(mode == Fullscreen::FSMODE_MAXIMIZED);
    if (previous != mode && BridgeView::xdgSurface(window)) {
        const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
            return item.second.client == mode && sameWindow(item.second.identity, window.get(), true);
        });
        if (found != fullscreenTransitions.end()) {
            const auto id = found->first;
            if (previous == Fullscreen::FSMODE_FULLSCREEN && mode != Fullscreen::FSMODE_FULLSCREEN
                && BridgeView::xdgSurface(window)->m_toplevel) {
                const auto size = BridgeView::xdgSurface(window)->m_toplevel->m_pendingApply.size;
                if (size.x >= 1 && size.y >= 1 && size.y < 32768) {
                    found->second.resize = FullscreenResize::Exit;
                    found->second.clientSize = size;
                    found->second.windowSize = window->sizeAnimation()->goal();
                }
            }
            trackFullscreenConfigure(id, window);
        }
    }
    g_pHyprRenderer->damageWindow(window, true);
}

bool clearConstrainedFullscreen(std::string id) {
    const auto found = fullscreenWindows.find(id);
    if (found == fullscreenWindows.end())
        return false;
    const auto previous = found->second;
    fullscreenWindows.erase(found);
    const auto window = previous.identity.window.lock();
    if (clientFullscreenFunction && window && sameWindow(previous.identity, window.get(), false)) {
        const auto modes = Fullscreen::controller()->getFullscreenModes(window);
        if (modes.internal == Fullscreen::FSMODE_NONE && modes.client == previous.client) {
            if (previous.client == Fullscreen::FSMODE_FULLSCREEN && sameWindow(previous.identity, window.get(), true)) {
                std::erase_if(fullscreenTransitions, [](const auto& item) {
                    return !item.second.waitingAck && item.second.resize == FullscreenResize::None && item.second.expires <= Clock::now();
                });
                if (fullscreenTransitions.size() < MAX_WINDOWS)
                    fullscreenTransitions[id] = {previous.identity, previous.originalClient, Clock::now() + std::chrono::seconds(1), {}, 1};
            } else if (const auto transition = fullscreenTransitions.find(id); transition != fullscreenTransitions.end()
                       && (transition->second.waitingAck || transition->second.expires > Clock::now())) {
                transition->second.client = previous.originalClient;
            }
            setClientFullscreen(window, previous.originalClient);
        }
    }
    return true;
}

bool pendingDesktopFullscreen(const EndedInteraction& ended) {
    return ended.restoreRequested && !ended.handedOff && ended.desktopFullscreen && ended.handoffDeadline > Clock::now();
}

void clearDesktopFullscreen(EndedInteraction& ended) {
    if (!ended.desktopFullscreen)
        return;
    const auto request = *ended.desktopFullscreen;
    const auto identity = ended.source;
    ended.desktopFullscreen.reset();
    ended.restoreRequested = false;
    ended.handedOff = true;
    const auto window = identity.window.lock();
    if (!window || !sameWindow(identity, window.get(), false))
        return;
    const auto modes = Fullscreen::controller()->getFullscreenModes(window);
    if (modes.internal != Fullscreen::FSMODE_NONE || modes.client != request.client.value_or(request.internal.value_or(Fullscreen::FSMODE_NONE)))
        return; // A later public fullscreen change owns this window now.
    const auto found = fullscreenWindows.find(identity.id);
    if (found != fullscreenWindows.end() && !sameWindow(found->second.identity, window.get(), false))
        return;
    fullscreenWindows.try_emplace(identity.id, ConstrainedFullscreen{identity, request.originalClient, modes.client});
    clearConstrainedFullscreen(identity.id); // Reuse the acknowledged private-client cleanup barrier.
}

void clearPendingDesktopFullscreen(bool force = false) {
    std::vector<std::string> owners;
    for (const auto& ended : endedInteractions)
        if (ended.desktopFullscreen && (force || !pendingDesktopFullscreen(ended) || reloadPending
            || (g_pSessionLockManager && g_pSessionLockManager->isSessionLocked())))
            owners.push_back(ended.owner);
    for (const auto& owner : owners) {
        const auto found = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& ended) { return ended.owner == owner; });
        if (found != endedInteractions.end())
            clearDesktopFullscreen(*found);
    }
}

void clearAllConstrainedFullscreen() {
    std::vector<std::string> ids;
    ids.reserve(fullscreenWindows.size());
    for (const auto& [id, value] : fullscreenWindows)
        ids.push_back(id);
    for (const auto& id : ids)
        clearConstrainedFullscreen(id);
}

void synchronizeConstrainedFullscreen() {
    std::vector<std::string> stale;
    for (const auto& [id, value] : fullscreenWindows) {
        const auto window = value.identity.window.lock();
        if (!window || !sameWindow(value.identity, window.get(), true)
            || window->m_ruleApplicator->noScreenShare().valueOrDefault())
            stale.push_back(id);
    }
    for (const auto& id : stale)
        clearConstrainedFullscreen(id);
    synchronizeFullscreenResizes();
    std::erase_if(fullscreenTransitions, [](const auto& item) {
        const auto window = item.second.identity.window.lock();
        return (!item.second.waitingAck && item.second.resize == FullscreenResize::None && item.second.expires <= Clock::now())
            || !window || !sameWindow(item.second.identity, window.get(), true);
    });
}

bool applyConstrainedFullscreen(const PHLWINDOW& window, Fullscreen::eFullscreenMode mode) {
    if (!fullscreenTarget(window))
        return false;
    mode = std::clamp(mode, Fullscreen::FSMODE_NONE, Fullscreen::FSMODE_FULLSCREEN);
    const auto modes = Fullscreen::controller()->getFullscreenModes(window);
    auto found = std::find_if(fullscreenWindows.begin(), fullscreenWindows.end(), [&](const auto& item) {
        return sameWindow(item.second.identity, window.get(), true);
    });
    if (modes.internal != Fullscreen::FSMODE_NONE)
        return false;
    if (mode == Fullscreen::FSMODE_NONE && found != fullscreenWindows.end()) {
        clearConstrainedFullscreen(found->first);
        return true;
    }
    if (found == fullscreenWindows.end()) {
        if (mode == modes.client) {
            setClientFullscreen(window, mode);
            return true;
        }
        if (!interaction || !sameWindow(interaction->identity, window.get(), true) || fullscreenWindows.size() >= MAX_WINDOWS)
            return false;
        ConstrainedFullscreen value{interaction->identity, modes.client, mode};
        const auto id = value.identity.id;
        found = fullscreenWindows.emplace(id, std::move(value)).first;
    } else
        found->second.client = mode;
    setClientFullscreen(window, mode);
    return true;
}

bool consumePassiveMaximizeEcho(const PHLWINDOW& window) {
    const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return item.second.client == Fullscreen::FSMODE_NONE && !item.second.maximizeFollowupHandled
            && (item.second.waitingAck || item.second.resize != FullscreenResize::None || item.second.expires > Clock::now())
            && sameWindow(item.second.identity, window.get(), true);
    });
    if (found == fullscreenTransitions.end())
        return false;
    // The app can leave passive picture-in-picture without an input helper.
    // Keep its one following restore-maximized echo out of the real layout,
    // just as the compositor suppresses that echo when leaving tiled fullscreen.
    found->second.maximizeFollowupHandled = true;
    return true;
}

void setFullscreenMode(Fullscreen::CFullscreenController* controller, PHLWINDOW window,
                       std::optional<Fullscreen::eFullscreenMode> internal,
                       std::optional<Fullscreen::eFullscreenMode> client, std::optional<bool> layoutAware
#if STASH_HYPRLAND_057
                       , Fullscreen::eFullscreenMutationContext context
#endif
                       ) {
    if (reloadPending && window && std::any_of(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return sameWindow(item.second.identity, window.get(), true);
    }))
        return; // Do not turn an application's cleanup echo into real fullscreen.
    if (window && interaction && !endingInteraction && !interaction->constrainFullscreen
        && sameWindow(interaction->identity, window.get(), true)
        && client.value_or(internal.value_or(Fullscreen::FSMODE_NONE)) != Fullscreen::FSMODE_NONE) {
        // Restoring an already-fullscreen hidden browser would briefly send
        // fullscreen=false for geometry, which cancels video DOM fullscreen.
        // Restore its ordinary window first, then apply this exact request once
        // the existing controller handoff verifies a public destination.
        const auto identity = interaction->identity;
        interaction->desktopFullscreen = DesktopFullscreenRequest{internal, client, layoutAware, controller->getFullscreenModes(window).client};
        requestRestore("source-fullscreen");
        // Geometry/focus changes can configure the client before Python finishes
        // the handoff. Acknowledge its request now, without layout fullscreen, so
        // that intermediate configure cannot cancel browser DOM/video fullscreen.
        if (sameWindow(identity, window.get(), true))
            setClientFullscreen(window, client.value_or(internal.value_or(Fullscreen::FSMODE_NONE)));
        return;
    }
    if (window) {
        const auto pending = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& item) {
            return item.restoreRequested && !item.handedOff && item.desktopFullscreen && item.handoffDeadline > Clock::now()
                && sameWindow(item.source, window.get(), false);
        });
        if (pending != endedInteractions.end()) {
            // Coalesce duplicate requests (including an app cancelling its own
            // request) without exposing or resizing the private source. Explicit
            // internal/client pairs belong to restoration/layout maintenance;
            // they must not replace the app's saved fullscreen intent.
            if (!internal.has_value() && client.has_value()) {
                const auto originalClient = pending->desktopFullscreen->originalClient;
                pending->desktopFullscreen = DesktopFullscreenRequest{internal, client, layoutAware, originalClient};
                setClientFullscreen(window, *client);
                return;
            }
            if (pending->desktopFullscreen->client.value_or(pending->desktopFullscreen->internal.value_or(Fullscreen::FSMODE_NONE)) != Fullscreen::FSMODE_NONE)
                return;
        }
    }
    if (window && !internal.has_value() && client == Fullscreen::FSMODE_MAXIMIZED && BridgeView::xdgSurface(window)
        && BridgeView::xdgSurface(window)->m_toplevel && BridgeView::xdgSurface(window)->m_toplevel->m_state.requestsMaximize == true
        && (!interaction || !interaction->constrainFullscreen || !sameWindow(interaction->identity, window.get(), true))
        && consumePassiveMaximizeEcho(window))
        return;
    if (window && !internal.has_value() && client == Fullscreen::FSMODE_NONE && BridgeView::xdgSurface(window)
        && BridgeView::xdgSurface(window)->m_toplevel && BridgeView::xdgSurface(window)->m_toplevel->m_state.requestsMaximize == true
        && controller->getFullscreenModes(window).client == Fullscreen::FSMODE_MAXIMIZED) {
        const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
            return item.second.client == Fullscreen::FSMODE_MAXIMIZED && !item.second.maximizeFollowupHandled
                && (item.second.waitingAck || item.second.expires > Clock::now())
                && sameWindow(item.second.identity, window.get(), true);
        });
        if (found != fullscreenTransitions.end()) {
            // onUpdateState treats a set_maximized echo as a toggle when the
            // saved client state was already maximized. Acknowledge that one
            // restore request instead of incorrectly configuring it normal.
            found->second.maximizeFollowupHandled = true;
            found->second.activationAllowance = 1;
            setClientFullscreen(window, Fullscreen::FSMODE_MAXIMIZED);
            return;
        }
    }
    if (fullscreenTarget(window)) {
        const auto modes = controller->getFullscreenModes(window);
        if (!applyConstrainedFullscreen(window, client.value_or(internal.value_or(modes.client))))
            endInteraction("fullscreen-unavailable");
        // Containment failure must not fall through to the real compositor
        // fullscreen path and expose or resize an owned hidden source.
        return;
    }
    if (window && !(interaction && !interaction->constrainFullscreen && sameWindow(interaction->identity, window.get(), true))
        && std::any_of(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
            return item.second.resize != FullscreenResize::None && sameWindow(item.second.identity, window.get(), true);
        }))
        return; // A passive cleanup request must not acquire real layout fullscreen.
    if (window)
        cancelFullscreenResize(window);
    auto original = reinterpret_cast<decltype(&setFullscreenMode)>(fullscreenModeHook->m_original);
#if STASH_HYPRLAND_057
    original(controller, window, internal, client, layoutAware, context);
#else
    original(controller, window, internal, client, layoutAware);
#endif
}

Config::Actions::ActionResult fullscreenWindow(Fullscreen::eFullscreenMode mode, bool layoutAware, std::optional<PHLWINDOW> requested) {
    const auto window = requested.value_or(Desktop::focusState()->window());
    if (fullscreenTarget(window)) {
        // Stock fullscreen bindings toggle against the internal mode. It stays
        // NONE here, so use the client mode for this one exact hidden source.
        const auto current = Fullscreen::controller()->getFullscreenModes(window).client;
        if (!applyConstrainedFullscreen(window, current == mode ? Fullscreen::FSMODE_NONE : mode))
            endInteraction("fullscreen-unavailable");
        return {};
    }
    using Original = Config::Actions::ActionResult (*)(Fullscreen::eFullscreenMode, bool, std::optional<PHLWINDOW>);
    return reinterpret_cast<Original>(fullscreenActionHook->m_original)(mode, layoutAware, requested);
}

void moveWindowToWorkspace(const Desktop::CGlobalWindowController* controller, PHLWINDOW window, PHLWORKSPACE workspace) {
    if (window && workspace && BridgeView::workspaceAddress(workspace) != WORKSPACE) {
        cancelFullscreenResize(window);
        const auto found = std::find_if(fullscreenWindows.begin(), fullscreenWindows.end(), [&](const auto& item) {
            return sameWindow(item.second.identity, window.get(), false);
        });
        if (found != fullscreenWindows.end())
            clearConstrainedFullscreen(found->first);
        cancelFullscreenResize(window);
    }
    using Original = void (*)(const Desktop::CGlobalWindowController*, PHLWINDOW, PHLWORKSPACE);
    reinterpret_cast<Original>(moveWorkspaceHook->m_original)(controller, window, workspace);
}

bool leased(CWindow* window) {
    const auto it = active.find(window);
    return it != active.end() && it->second.window.lock().get() == window && sameWindow(it->second, window, true);
}

uint32_t eventTime() {
    return static_cast<uint32_t>(std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now().time_since_epoch()).count());
}

bool surfaceOwnedBy(const Identity& identity, const SP<CWLSurfaceResource>& surface) {
    const auto window = identity.window.lock();
    if (!surface || !window || !sameWindow(identity, window.get(), false) || !window->wlSurface())
        return false;
    const auto root = window->wlSurface()->resource();
    if (!root)
        return false;
    if (surface == root)
        return true;
    bool found = false;
    root->breadthfirst([&](SP<CWLSurfaceResource> candidate, const Vector2D&, void*) {
        found = found || candidate == surface;
    }, nullptr);
    if (!found && BridgeView::popups(window)) {
        BridgeView::popups(window)->breadthfirst([&](SP<Desktop::View::CPopup> popup, void*) {
            if (found || !popup || !popup->wlSurface() || !popup->wlSurface()->resource())
                return;
            popup->wlSurface()->resource()->breadthfirst([&](SP<CWLSurfaceResource> candidate, const Vector2D&, void*) {
                found = found || candidate == surface;
            }, nullptr);
        }, nullptr);
    }
    return found;
}

bool sourceHasConstraint(const Identity& identity) {
    // InputManager removes spent one-shot constraints from this list. Checking
    // the live list avoids mistaking their surviving protocol objects for a
    // pointer lock that could activate when the source receives keyboard focus.
    for (const auto& weak : g_pInputManager->m_constraints) {
        const auto constraint = weak.lock();
        const auto owner = constraint ? constraint->owner() : nullptr;
        if (owner && surfaceOwnedBy(identity, owner->resource()))
            return true;
    }
    return false;
}

PHLWINDOW keyboardWindow() {
    if (!interaction || !interaction->keyboardFocused)
        return nullptr;
    const auto window = interaction->identity.window.lock();
    return window && sameWindow(interaction->identity, window.get(), true)
        && surfaceOwnedBy(interaction->identity, g_pSeatManager->m_state.keyboardFocus.lock()) ? window : nullptr;
}

PHLWINDOW focusedWindow(Desktop::CFocusState* state) {
    // Normal focusWindow would expose the hidden workspace. Keep compositor
    // window commands aligned with the real keyboard target using the public
    // focus getters, while the normal visible workspace remains untouched.
    if (releaseTarget) {
        const auto window = releaseTarget->identity.window.lock();
        return window && sameWindow(releaseTarget->identity, window.get(), false) ? window : nullptr;
    }
    if (const auto window = keyboardWindow())
        return window;
    using Original = PHLWINDOW (*)(Desktop::CFocusState*);
    return reinterpret_cast<Original>(focusWindowHook->m_original)(state);
}

SP<CWLSurfaceResource> focusedSurface(Desktop::CFocusState* state) {
    if (releaseTarget)
        return releaseTarget->surface.lock();
    if (const auto window = keyboardWindow()) {
        const auto focused = g_pSeatManager->m_state.keyboardFocus.lock();
        const auto root = window->wlSurface()->resource();
        return surfaceOwnedBy(interaction->identity, focused) ? focused : root;
    }
    using Original = SP<CWLSurfaceResource> (*)(Desktop::CFocusState*);
    return reinterpret_cast<Original>(focusSurfaceHook->m_original)(state);
}

void keyboardSend(CSeatManager* seat, uint32_t time, uint32_t key, wl_keyboard_key_state state) {
    using Original = void (*)(CSeatManager*, uint32_t, uint32_t, wl_keyboard_key_state);
    if (state == WL_KEYBOARD_KEY_STATE_RELEASED && releasedKeys.erase(key))
        return; // InputManager has still consumed its matching physical release.
    if (const auto window = keyboardWindow()) {
        const auto focus = seat->m_state.keyboardFocus.lock();
        if (surfaceOwnedBy(interaction->identity, focus)) {
            if (state == WL_KEYBOARD_KEY_STATE_PRESSED)
                interaction->keys.insert(key);
            else
                interaction->keys.erase(key);
            ++interaction->keyEvents;
        }
    }
    reinterpret_cast<Original>(keyboardSendHook->m_original)(seat, time, key, state);
    if (state == WL_KEYBOARD_KEY_STATE_RELEASED && pendingHoverEntry)
        retryPendingHover();
}

#if STASH_HYPRLAND_057
using Keybinds::CKeybindManager;
#endif

bool hasExclusiveKeyboardLayer() {
#if STASH_HYPRLAND_057
    return !g_pInputManager->m_exclusiveKeyboardLSes.empty();
#else
    return !g_pInputManager->m_exclusiveLSes.empty();
#endif
}

void postPreviewEvent(const std::string& name, const std::string& data) {
#if STASH_HYPRLAND_057
    const auto& socket = IPC::Socket2::sock();
#else
    const auto& socket = g_pEventManager;
#endif
    if (socket)
        socket->postEvent({name, data});
}

std::string alwaysKeyboardMonitor(const std::string& owner) {
    if (!interaction || interaction->sceneOwner.empty()
        || (!owner.empty() && interaction->sceneOwner != owner) || !keyboardWindow())
        return {};
    const auto monitor = interaction->monitor.lock();
    return monitor ? monitor->m_name : "";
}

void notifyAlways(const std::string& owner) {
    if (owner.empty())
        return;
    const auto activeId = interaction && interaction->sceneOwner == owner ? interaction->identity.id : "";
    const auto hoverId = alwaysHover && alwaysHover->owner == owner ? alwaysHover->identity.id : "";
    postPreviewEvent("window-stash-always", owner + "," + std::to_string(++alwaysRevision) + "," + activeId + "," + hoverId + "," + alwaysKeyboardMonitor(owner));
}

void yieldHoverFocus() {
    pendingHoverEntry.reset();
    if (interaction && interaction->followPointer)
        yieldedHoverFocus = {interaction->sceneOwner, interaction->identity.id, interaction->monitor, interaction->rect};
}

bool keybindEvent(CKeybindManager* manager, std::any data, SP<IKeyboard> keyboard) {
    // A deferred physical release belongs to the same original application,
    // even if an exit already restored ordinary keyboard focus. This also keeps
    // release-triggered WM bindings from acting on an unrelated visible app.
    struct ReleaseScope {
        std::optional<ReleasedKey> previous;
        ~ReleaseScope() { releaseTarget = std::move(previous); }
    } releaseScope{releaseTarget};
    const auto event = std::any_cast<IKeyboard::SKeyEvent>(&data);
    if (event && event->state == WL_KEYBOARD_KEY_STATE_PRESSED && interaction && validateInteraction()
        && interaction->exitSymbol != XKB_KEY_NoSymbol && keyboard && keyboard->m_xkbState) {
        const auto symbol = xkb_state_key_get_one_sym(keyboard->m_xkbState, event->keycode + 8);
        const auto modifiers = static_cast<uint32_t>(g_pInputManager->getModsFromAllKBs()) & 77U;
        if (xkb_keysym_to_lower(symbol) == xkb_keysym_to_lower(interaction->exitSymbol) && modifiers == interaction->exitModifiers) {
            // Consume only this session's explicit exit press. InputManager did
            // not record it, so its later release cannot leak to another app.
            yieldHoverFocus();
            endInteraction("shortcut");
            return false;
        }
    }
    if (event && event->state == WL_KEYBOARD_KEY_STATE_RELEASED) {
        const auto previous = releasedKeys.find(event->keycode);
        if (previous != releasedKeys.end())
            releaseTarget = previous->second;
    }
    using Original = bool (*)(CKeybindManager*, std::any, SP<IKeyboard>);
    return reinterpret_cast<Original>(keybindHook->m_original)(manager, std::move(data), keyboard);
}

void acquireKeyboard() {
    if (!interaction || !interaction->keyboard || interaction->keyboardFocused || !keyboardSupported)
        return;
    const auto window = interaction->identity.window.lock();
    if (!window || !sameWindow(interaction->identity, window.get(), true) || !g_pSeatManager->m_keyboard)
        return;
    if (sourceHasConstraint(interaction->identity)) {
        endInteraction("pointer-constrained");
        return;
    }
    if (g_pSessionLockManager->isSessionLocked() || hasExclusiveKeyboardLayer())
        return;
    const auto owner = interaction->owner;
    const auto root = window->wlSurface()->resource();
    if (!surfaceOwnedBy(interaction->identity, g_pSeatManager->m_state.keyboardFocus.lock())) {
        interaction->previousWindow = Desktop::focusState()->window();
        interaction->previousSurface = g_pSeatManager->m_state.keyboardFocus;
    }
    interaction->keyboardSurface = root;
    interaction->lastOwnedKeyboardSurface = root;
    interaction->keyboardFocused = true;
    changingKeyboardFocus = true;
    if (const auto previous = interaction->previousWindow.lock(); previous && previous != window && previous->wlSurface())
        g_pXWaylandManager->activateSurface(previous->wlSurface()->resource(), false);
    Desktop::focusState()->rawSurfaceFocus(root, window);
    changingKeyboardFocus = false;
    if (currentOwner(owner)) {
        if (g_pSeatManager->m_state.keyboardFocus != root)
            interaction->keyboardFocused = false;
        notifyAlways(interaction->sceneOwner);
    }
}

void restoreKeyboard(Interaction& previous, bool refocus) {
    if (!g_pSeatManager)
        return;
    changingKeyboardFocus = true;
    const auto root = previous.keyboardSurface.lock();
    const auto focused = g_pSeatManager->m_state.keyboardFocus.lock();
    const bool ownsFocus = surfaceOwnedBy(previous.identity, focused)
        || (focused && previous.keyboardFocused && previous.lastOwnedKeyboardSurface == focused);
    if (!previous.keyboardFocused && !ownsFocus) {
        changingKeyboardFocus = false;
        return;
    }
    if (ownsFocus && keyboardSendHook) {
        using Original = void (*)(CSeatManager*, uint32_t, uint32_t, wl_keyboard_key_state);
        for (const auto key : previous.keys) {
            reinterpret_cast<Original>(keyboardSendHook->m_original)(g_pSeatManager.get(), eventTime(), key, WL_KEYBOARD_KEY_STATE_RELEASED);
            releasedKeys[key] = {previous.identity, root};
        }
        g_pSeatManager->sendKeyboardMods(0, 0, 0, 0);
    }
    if (root)
        g_pXWaylandManager->activateSurface(root, false);
    if (ownsFocus || (previous.keyboardFocused && !focused)) {
        if (g_pSessionLockManager->isSessionLocked()) {
            // Leave an already focused lock surface untouched; never enter a
            // hidden application in order to clean up its input while locked.
            g_pSeatManager->setKeyboardFocus(nullptr);
        } else if (refocus)
            restoreVisibleFocus(previous.previousWindow, previous.previousSurface);
    }
    changingKeyboardFocus = false;
}

void keyboardFocusChanged() {
    if (changingKeyboardFocus || endingInteraction)
        return;
    if (!interaction) {
        pendingHoverEntry.reset();
        return;
    }
    const auto root = interaction->keyboardSurface.lock();
    const auto focus = g_pSeatManager->m_state.keyboardFocus.lock();
    if (!interaction->keyboard || !interaction->keyboardFocused) {
        // An application popup grab must not silently opt a mouse-only card in
        // to keyboard input. Its pointer events remain scoped to the popup tree.
        if (surfaceOwnedBy(interaction->identity, focus)) {
            changingKeyboardFocus = true;
            if (const auto previous = interaction->previousSurface.lock())
                g_pSeatManager->setKeyboardFocus(previous);
            else
                g_pSeatManager->setKeyboardFocus(nullptr);
            changingKeyboardFocus = false;
        }
        return;
    }
    if (surfaceOwnedBy(interaction->identity, focus)) {
        interaction->lastOwnedKeyboardSurface = focus;
        return;
    }
    if (!focus && root && !g_pSessionLockManager->isSessionLocked() && !hasExclusiveKeyboardLayer()) {
        changingKeyboardFocus = true;
        g_pSeatManager->setKeyboardFocus(root);
        Event::bus()->m_events.input.keyboard.focus.emit(root);
        changingKeyboardFocus = false;
        return;
    }
    // An external focus change owns the seat now. It already received Wayland's
    // enter/held-key state; keep normal release bookkeeping for that transition.
    interaction->keyboardFocused = false;
    yieldHoverFocus();
    notifyAlways(interaction->sceneOwner);
    interaction->keys.clear();
    if (root)
        g_pXWaylandManager->activateSurface(root, false);
}

void keyboardEvent(const IKeyboard::SKeyEvent& event, Event::SCallbackInfo&) {
    if (event.state == WL_KEYBOARD_KEY_STATE_PRESSED)
        releasedKeys.erase(event.keycode);
    if (interaction)
        validateInteraction();
}

void rememberEnd(const std::string& owner, const std::string& id, const std::string& reason, const Interaction* previous = nullptr) {
    std::erase_if(endedInteractions, [&](const auto& ended) { return ended.owner == owner; });
    EndedInteraction ended;
    ended.owner = owner;
    ended.id = id;
    ended.reason = reason;
    if (previous) {
        ended.sceneOwner = previous->sceneOwner;
        if (const auto monitor = previous->monitor.lock())
            ended.monitor = monitor->m_name;
        ended.source = previous->identity;
        ended.children = previous->pendingChildren;
        ended.initialWindows = previous->initialWindows;
        ended.previousWindow = previous->previousWindow;
        ended.previousSurface = previous->previousSurface;
        ended.constrainFullscreen = previous->constrainFullscreen;
        ended.activationOrigin = previous->activationOrigin;
        ended.pointerActivationAllowance = previous->pointerActivationAllowance;
        ended.pointerActivationRemainingMs = std::max<int64_t>(0, std::chrono::duration_cast<std::chrono::milliseconds>(previous->pointerActivationDeadline - Clock::now()).count());
        ended.clientActivationEvents = previous->clientActivationEvents;
        ended.keyboardActivationAcknowledgements = previous->keyboardActivationAcknowledgements;
        ended.pointerActivationAcknowledgements = previous->pointerActivationAcknowledgements;
        ended.fullscreenActivationAcknowledgements = previous->fullscreenActivationAcknowledgements;
        ended.desktopFullscreen = previous->desktopFullscreen;
        ended.restoreRequested = restoreReason(reason);
        ended.handoffDeadline = Clock::now() + HANDOFF_TIME;
    }
    endedInteractions.push_back(std::move(ended));
    while (endedInteractions.size() > 64) {
        auto expired = std::move(endedInteractions.front());
        endedInteractions.pop_front();
        clearDesktopFullscreen(expired);
    }
}

void endInteraction(const std::string& reason, bool refocus) {
    if (!interaction || endingInteraction)
        return;
    endingInteraction = true;
    changingKeyboardFocus = true;
    cancelSourceDrag(interaction->identity.id);
    dismissPopups(interaction->identity);
    if (const auto window = interaction->identity.window.lock(); window && g_layoutManager->dragController()->target() == window->layoutTarget())
        g_layoutManager->endDragTarget();
    auto previous = std::move(*interaction);
    interaction.reset();
    if (reason == "capture-unavailable" || reason == "keyboard-unavailable" || reason == "window-unavailable"
        || reason == "surface-unavailable")
        clearConstrainedFullscreen(previous.identity.id);
    rememberEnd(previous.owner, previous.identity.id, reason, &previous);
    restoreKeyboard(previous, refocus);
    if (g_pSeatManager) {
        const auto grabbed = previous.grab.lock();
        if (grabbed && !previous.buttons.empty()) {
            // Release to the exact grab surface, never to a replacement client.
            // A lockscreen that already owns focus must never be displaced.
            if (!g_pSessionLockManager->isSessionLocked())
                g_pSeatManager->setPointerFocus(grabbed, previous.lastLocal);
            if (g_pSeatManager->m_state.pointerFocus == grabbed) {
                for (const auto button : previous.buttons)
                    g_pSeatManager->sendPointerButton(eventTime(), button, WL_POINTER_BUTTON_STATE_RELEASED);
                g_pSeatManager->sendPointerFrame();
            }
        }
    }
    releasedButtons.insert(previous.buttons.begin(), previous.buttons.end());
    // Refocusing here can revoke Qt's management grab or synchronously emit
    // motion while endingInteraction is true, cancelling an owned Super drag.
    // The scoped physical gesture already owns pointer focus until release.
    if (refocus && managementButtons.empty() && !superClickGesture && g_pInputManager
        && g_pSessionLockManager && !g_pSessionLockManager->isSessionLocked()) {
        // A full refocus also queries keyboard-interactive layers at the
        // pointer. Preserve the restored keyboard target on explicit release.
        if (previous.followPointer && (reason == "shortcut" || reason == "pointer-left")) {
#if STASH_HYPRLAND_057
            g_pInputManager->refocusPointer();
#endif
        } else
            g_pInputManager->refocus();
    }
    changingKeyboardFocus = false;
    endingInteraction = false;
    notifyAlways(previous.sceneOwner);
}

bool restoreReason(const std::string& reason) {
    return reason == "modal-dialog" || reason == "source-fullscreen" || reason == "popup-outside"
        || reason == "source-activation" || reason == "window-management";
}

bool privateWindow(const PHLWINDOW& window) {
    return window && BridgeView::mappedWindow(window) && window->m_workspace && BridgeView::workspaceAddress(window->m_workspace) == WORKSPACE;
}

bool stashTagged(const PHLWINDOW& window) {
    if (!window)
        return false;
    const auto& tags = window->m_ruleApplicator->m_tagKeeper.getTags();
    return std::any_of(tags.begin(), tags.end(), [](const auto& tag) { return tag.starts_with("window-stash-"); });
}

Identity windowIdentity(const PHLWINDOW& window) {
    Identity identity;
    identity.address = reinterpret_cast<uintptr_t>(window.get());
    identity.pid = BridgeView::pid(window);
    identity.stable = BridgeView::stableId(window);
    identity.window = window;
    return identity;
}

bool descendantOf(const PHLWINDOW& window, const PHLWINDOW& parent) {
    if (!window || !parent || window == parent)
        return false;
    auto current = BridgeView::parent(window);
    for (int depth = 0; current && depth < 32; ++depth) {
        if (current == parent)
            return true;
        current = BridgeView::parent(current);
    }
    return false;
}

bool pendingHandoff(const EndedInteraction& ended) {
    return ended.restoreRequested && !ended.handedOff && ended.handoffDeadline > Clock::now();
}

bool pendingRelative(EndedInteraction& ended, const PHLWINDOW& candidate) {
    if (!pendingHandoff(ended) || !candidate)
        return false;
    const auto source = ended.source.window.lock();
    if (!source || !sameWindow(ended.source, source.get(), false))
        return false;
    if (candidate == source)
        return true;
    if (stashTagged(candidate) || !descendantOf(candidate, source))
        return false;
    if (!ended.initialWindows.contains(BridgeView::stableId(candidate)) && ended.children.size() < 16
        && std::none_of(ended.children.begin(), ended.children.end(), [&](const auto& child) {
        return sameWindow(child, candidate.get(), false);
    }))
        ended.children.push_back(windowIdentity(candidate));
    return true;
}

bool ownsPopupGrab(const PHLWINDOW& window) {
    const auto grab = g_pSeatManager->m_seatGrab;
    if (!grab || !window || !window->wlSurface())
        return false;
    if (grab->accepts(window->wlSurface()->resource()))
        return true;
    bool found = false;
    if (BridgeView::popups(window)) {
        BridgeView::popups(window)->breadthfirst([&](SP<Desktop::View::CPopup> popup, void*) {
            if (popup && popup->wlSurface() && popup->wlSurface()->resource() && grab->accepts(popup->wlSurface()->resource()))
                found = true;
        }, nullptr);
    }
    return found;
}

void dismissPopups(const Identity& identity) {
    const auto window = identity.window.lock();
    if (!window || !sameWindow(identity, window.get(), true))
        return;
    if (ownsPopupGrab(window))
        g_pSeatManager->setGrab(nullptr);
    if (!BridgeView::popups(window))
        return;
    std::vector<SP<CXDGPopupResource>> resources;
    BridgeView::popups(window)->breadthfirst([&](SP<Desktop::View::CPopup> popup, void*) {
        if (!popup || !BridgeView::mappedPopup(popup) || !popup->wlSurface() || !popup->wlSurface()->resource())
            return;
        const auto role = dynamicPointerCast<CXDGSurfaceRole>(popup->wlSurface()->resource()->m_role);
        if (role && role->m_xdgSurface && role->m_xdgSurface->m_popup)
            resources.push_back(role->m_xdgSurface->m_popup.lock());
    }, nullptr);
    for (const auto& popup : resources)
        popup->done();
}

void restoreVisibleFocus(const PHLWINDOWREF& previousWindow, const WP<CWLSurfaceResource>& previousSurface) {
    if (g_pSessionLockManager->isSessionLocked() || hasExclusiveKeyboardLayer())
        return;
    const auto window = previousWindow.lock();
    const auto surface = previousSurface.lock();
    if (window && BridgeView::mappedWindow(window) && window->m_workspace && BridgeView::visible(window->m_workspace))
        Desktop::focusState()->rawWindowFocus(window, Desktop::FOCUS_REASON_OTHER, surface);
    else if (surface && surface->m_hlSurface && surface->m_hlSurface->view() && BridgeView::canRestoreFocus(surface->m_hlSurface->view()))
        Desktop::focusState()->rawSurfaceFocus(surface);
    else
        Desktop::focusState()->rawWindowFocus(nullptr, Desktop::FOCUS_REASON_OTHER);
}

void requestRestore(const std::string& reason, const PHLWINDOW& child) {
    if (!interaction || endingInteraction)
        return;
    const auto source = interaction->identity.window.lock();
    if (!source || !sameWindow(interaction->identity, source.get(), true))
        return;
    if (child && !stashTagged(child) && descendantOf(child, source)
        && !interaction->initialWindows.contains(BridgeView::stableId(child)) && interaction->pendingChildren.size() < 16)
        interaction->pendingChildren.push_back(windowIdentity(child));
    endInteraction(reason);
}

bool consumeFullscreenTransition(const PHLWINDOW& candidate) {
    const auto found = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return (item.second.waitingAck || item.second.expires > Clock::now()) && item.second.activationAllowance
            && sameWindow(item.second.identity, candidate.get(), true);
    });
    if (found == fullscreenTransitions.end())
        return false;
    const auto identity = found->second.identity;
    const auto expected = found->second.client;
    const auto modes = Fullscreen::controller()->getFullscreenModes(candidate);
    if (modes.internal != Fullscreen::FSMODE_NONE || modes.client != expected)
        return false;
    const auto current = fullscreenTransitions.find(identity.id);
    if (current == fullscreenTransitions.end() || (!current->second.waitingAck && current->second.expires <= Clock::now())
        || !current->second.activationAllowance || !sameWindow(current->second.identity, candidate.get(), true))
        return false;
    --current->second.activationAllowance;
    return true;
}

bool guardPassiveFullscreenActivation(const PHLWINDOW& candidate, bool explicitFocus) {
    if (!candidate || (interaction && sameWindow(interaction->identity, candidate.get(), true)))
        return false;
    if (!explicitFocus && consumeFullscreenTransition(candidate))
        return true;
    const auto fullscreen = std::find_if(fullscreenWindows.begin(), fullscreenWindows.end(), [&](const auto& item) {
        return sameWindow(item.second.identity, candidate.get(), true);
    });
    const auto transition = std::find_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return (item.second.waitingAck || item.second.expires > Clock::now()) && sameWindow(item.second.identity, candidate.get(), true);
    });
    if (fullscreen == fullscreenWindows.end() && transition == fullscreenTransitions.end())
        return false;
    const auto identity = fullscreen != fullscreenWindows.end() ? fullscreen->second.identity : transition->second.identity;
    const auto requested = fullscreen != fullscreenWindows.end() ? fullscreen->second.restoreRequested : transition->second.restoreRequested;
    // The source has no input helper after Stop. Ask the ordinary controller to
    // restore only its UUID; never open the private workspace as a shortcut.
    if (interaction)
        endInteraction("replaced");
    if (sameWindow(identity, candidate.get(), true) && Clock::now() - requested >= std::chrono::seconds(1)) {
        // Update before emitting, and keep no map iterators across callbacks.
        if (const auto found = fullscreenWindows.find(identity.id); found != fullscreenWindows.end())
            found->second.restoreRequested = Clock::now();
        if (const auto found = fullscreenTransitions.find(identity.id); found != fullscreenTransitions.end())
            found->second.restoreRequested = Clock::now();
        postPreviewEvent("window-stash-restore", identity.id);
    }
    return true;
}

bool guardActivation(const PHLWINDOW& candidate, bool explicitFocus = false, const std::string& origin = "") {
    if (consumeDragActivation(candidate, explicitFocus))
        return true;
    if (privateWindow(candidate)) {
        if (interaction) {
            const auto source = interaction->identity.window.lock();
            if (source && sameWindow(interaction->identity, source.get(), true)) {
                if (candidate == source) {
                    interaction->activationOrigin = origin;
                    requestRestore("source-activation");
                    return true;
                }
                if (!stashTagged(candidate) && descendantOf(candidate, source)) {
                    requestRestore("modal-dialog", candidate);
                    return true;
                }
            }
        }
        for (auto& ended : endedInteractions)
            if (pendingRelative(ended, candidate))
                return true;
        if (guardPassiveFullscreenActivation(candidate, explicitFocus))
            return true;
    }
    return false;
}

Config::Actions::ActionResult dispatchFocus(PHLWINDOW candidate) {
    if (candidate && !privateWindow(candidate))
        yieldHoverFocus();
    if (guardActivation(candidate, true, "dispatcher-focus"))
        return {};
    // The focus dispatcher changes workspaces before rawWindowFocus. Guarding
    // here prevents even a transient exposure of every other stashed window.
    using Original = Config::Actions::ActionResult (*)(PHLWINDOW);
    return reinterpret_cast<Original>(dispatchFocusHook->m_original)(candidate);
}

void activateWindow(CWindow* window, bool force) {
    if (window) {
        const auto candidate = window->m_self.lock();
        if (!force && consumeDragActivation(candidate, false))
            return;
        if (!force && interaction && !endingInteraction && sameWindow(interaction->identity, window, true)) {
            ++interaction->clientActivationEvents;
            interaction->activationOrigin = "client-activate";
            if (keyboardWindow() == candidate) {
                // Browser tab commands request activation even though this
                // exact source already owns keyboard focus. Match ordinary
                // activation's already-focused no-op; explicit dispatcher or
                // forced activation still takes the normal restoration path.
                ++interaction->keyboardActivationAcknowledgements;
                return;
            }
            if (consumeFullscreenTransition(candidate)) {
                ++interaction->fullscreenActivationAcknowledgements;
                return;
            }
            if (!interaction->keyboard && interaction->pointerActivationAllowance
                && interaction->pointerActivationDeadline > Clock::now()) {
                // Mouse-only browser controls can request activation before
                // their following fullscreen request. Chromium emits two
                // tokens for one press; bound acknowledgements per routed
                // press/release without granting keyboard focus or promotion.
                --interaction->pointerActivationAllowance;
                ++interaction->pointerActivationAcknowledgements;
                return;
            }
        }
        if (guardActivation(candidate, force, force ? "forced-client-activate" : "client-activate"))
            return;
    }
    // Forced activation retains its explicit restoration behavior even when
    // the virtual keyboard target is this source.
    using Original = void (*)(CWindow*, bool);
    reinterpret_cast<Original>(windowActivateHook->m_original)(window, force);
}

void rawWindowFocus(Desktop::CFocusState* state, PHLWINDOW candidate, Desktop::eFocusReason reason, SP<CWLSurfaceResource> surface) {
    using Original = void (*)(Desktop::CFocusState*, PHLWINDOW, Desktop::eFocusReason, SP<CWLSurfaceResource>);
    if (reason == Desktop::FOCUS_REASON_FFM && consumeDragActivation(candidate, false))
        return;
    if (interaction && !endingInteraction && candidate && BridgeView::mappedWindow(candidate) && candidate->m_workspace
        && !BridgeView::special(candidate->m_workspace) && reason == Desktop::FOCUS_REASON_NEW_WINDOW
        && !interaction->initialWindows.contains(BridgeView::stableId(candidate)) && !stashTagged(candidate)) {
        const auto identity = windowIdentity(candidate);
        // A new public window already has a legitimate destination. End the
        // old route without restoring its source or stealing the incoming
        // focus. Existing mapped siblings continue to follow normal policy.
        endInteraction("new-window", false);
        if (!sameWindow(identity, candidate.get(), false) || !candidate->m_workspace || BridgeView::special(candidate->m_workspace))
            return;
    }
    if (privateWindow(candidate)) {
        if (interaction) {
            const auto source = interaction->identity.window.lock();
            if (source && sameWindow(interaction->identity, source.get(), true)) {
                const bool related = candidate == source || descendantOf(candidate, source);
                if (related && endingInteraction)
                    return;
                if (candidate == source) {
                    if (reason == Desktop::FOCUS_REASON_FFM) {
                        // Popup-grab teardown wants its parent again. Keep the
                        // miniature's input focus; do not expose its workspace.
                        if (interaction->keyboard && interaction->keyboardFocused) {
                            changingKeyboardFocus = true;
                            g_pSeatManager->setKeyboardFocus(source->wlSurface()->resource());
                            Event::bus()->m_events.input.keyboard.focus.emit(source->wlSurface()->resource());
                            changingKeyboardFocus = false;
                        } else if (surfaceOwnedBy(interaction->identity, g_pSeatManager->m_state.keyboardFocus.lock()))
                            restoreVisibleFocus(interaction->previousWindow, interaction->previousSurface);
                        return;
                    }
                    interaction->activationOrigin = "raw-focus-" + std::to_string(reason);
                    requestRestore("source-activation");
                    return;
                }
                if (related && !stashTagged(candidate)) {
                    requestRestore("modal-dialog", candidate);
                    return;
                }
                if (reason == Desktop::FOCUS_REASON_NEW_WINDOW && !stashTagged(candidate)
                    && !interaction->initialWindows.contains(BridgeView::stableId(candidate))) {
                    const auto monitor = interaction->monitor.lock();
                    const auto destination = monitor ? monitor->m_activeWorkspace : nullptr;
                    if (destination && !BridgeView::special(destination) && BridgeView::visible(destination)) {
                        Desktop::globalWindowController()->moveWindowToWorkspace(candidate, destination);
                        endInteraction("new-window");
                    } else
                        return;
                }
            }
        }
        // A dismissed popup can finish its grab after the input lease ended.
        // Its old parent still must not open SPECIAL or steal keyboard focus.
        for (auto it = endedInteractions.rbegin(); it != endedInteractions.rend(); ++it) {
            if (pendingRelative(*it, candidate))
                return;
            if (sameWindow(it->source, candidate.get(), true)) {
                if (reason == Desktop::FOCUS_REASON_FFM) {
                    if (!endingInteraction)
                        restoreVisibleFocus(it->previousWindow, it->previousSurface);
                    return;
                }
            }
        }
        if (reason == Desktop::FOCUS_REASON_FFM) {
            if (std::any_of(fullscreenWindows.begin(), fullscreenWindows.end(), [&](const auto& item) {
                return sameWindow(item.second.identity, candidate.get(), true);
            }) || std::any_of(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
                return (item.second.waitingAck || item.second.expires > Clock::now()) && sameWindow(item.second.identity, candidate.get(), true);
            }))
                return;
        } else if (guardPassiveFullscreenActivation(candidate, true))
            return;
    }
    reinterpret_cast<Original>(rawFocusHook->m_original)(state, candidate, reason, surface);
}

void warpCursor(CWindow* window, bool force) {
    if (window && window->m_workspace && BridgeView::workspaceAddress(window->m_workspace) == WORKSPACE) {
        if (interaction) {
            const auto source = interaction->identity.window.lock();
            if (source && sameWindow(interaction->identity, source.get(), true)
                && (window == source.get() || descendantOf(window->m_self.lock(), source)))
                return;
        }
        for (auto& ended : endedInteractions)
            if (pendingRelative(ended, window->m_self.lock()))
                return;
    }
    using Original = void (*)(CWindow*, bool);
    reinterpret_cast<Original>(warpCursorHook->m_original)(window, force);
}

void activateConstraint(CPointerConstraint* constraint) {
    const auto owner = constraint->owner();
    if (interaction && owner && surfaceOwnedBy(interaction->identity, owner->resource())) {
        // A lock request can activate immediately inside the protocol handler,
        // before the next timer/input validation. Do not let that activation
        // confine or warp the physical cursor out of the miniature.
        endInteraction("pointer-constrained");
        return;
    }
    using Original = void (*)(CPointerConstraint*);
    reinterpret_cast<Original>(constraintActivateHook->m_original)(constraint);
}

bool validateInteraction() {
    if (!interaction || endingInteraction)
        return false;
    auto& current = *interaction;
    const auto window = current.identity.window.lock();
    const auto monitor = current.monitor.lock();
    const char* reason = nullptr;
    if (current.expires <= Clock::now())
        reason = "expired";
    else if (!window || !sameWindow(current.identity, window.get(), true))
        reason = "window-unavailable";
    else if (!window->wlSurface() || !window->wlSurface()->resource() || !window->wlSurface()->resource()->m_mapped)
        reason = "surface-unavailable";
    else if (window->m_ruleApplicator->noScreenShare().valueOrDefault())
        reason = "capture-unavailable";
    else if (current.keyboard && window->m_ruleApplicator->noFocus().valueOrDefault())
        reason = "keyboard-unavailable";
    else if (g_pSessionLockManager->isSessionLocked())
        reason = "locked";
    else if (hasExclusiveKeyboardLayer())
        reason = "exclusive-overlay";
    else if (!monitor || !State::monitorState()->contains(monitor) || !monitor->m_dpmsStatus)
        reason = "display-unavailable";
    else if (g_pInputManager->isConstrained() || sourceHasConstraint(current.identity))
        reason = "pointer-constrained";
    else if (g_layoutManager->dragController()->target() == window->layoutTarget())
        reason = "window-management";
    else if (grabbedPopupOutside(window))
        reason = "popup-outside";
    if (reason) {
        endInteraction(reason);
        return false;
    }
    // A dismissed popup can remain the seat's keyboard target after the
    // compositor removes it from the source window's popup tree.
    if (current.keyboardFocused && !changingKeyboardFocus && !g_pSeatManager->m_seatGrab) {
        const auto focus = g_pSeatManager->m_state.keyboardFocus.lock();
        const auto root = current.keyboardSurface.lock();
        if (root && focus && focus != root && focus == current.lastOwnedKeyboardSurface
            && !surfaceOwnedBy(current.identity, focus)) {
            const auto owner = current.owner;
            changingKeyboardFocus = true;
            g_pSeatManager->setKeyboardFocus(root);
            if (currentOwner(owner) && g_pSeatManager->m_state.keyboardFocus == root) {
                interaction->lastOwnedKeyboardSurface = root;
                Event::bus()->m_events.input.keyboard.focus.emit(root);
            }
            changingKeyboardFocus = false;
            if (!currentOwner(owner))
                return false;
            notifyAlways(interaction->sceneOwner);
        }
    }
    return true;
}

bool managementHit(const Vector2D& global) {
    if (!interaction)
        return false;
    for (const auto& excluded : interaction->excludeRects)
        if (excluded.containsPoint(global))
            return true;
    return false;
}

bool contentHit(const Vector2D& global) {
    return interaction && interaction->rect.containsPoint(global) && !managementHit(global);
}

bool grabbedPopupOutside(const PHLWINDOW& window) {
    // Hover tooltips do not change window placement. Only an application's
    // grabbed menu/popover needs the full-window fallback when it is clipped.
    if (!window || !BridgeView::popups(window) || !ownsPopupGrab(window))
        return false;
    const CBox source{window->position(Desktop::View::IGeometric::GEOMETRIC_CURRENT), window->size(Desktop::View::IGeometric::GEOMETRIC_CURRENT)};
    bool outside = false;
    BridgeView::popups(window)->breadthfirst([&](SP<Desktop::View::CPopup> popup, void*) {
        if (!popup || !BridgeView::mappedPopup(popup) || !popup->wlSurface() || !popup->wlSurface()->resource())
            return;
        const auto resource = popup->wlSurface()->resource();
        const auto role = dynamicPointerCast<CXDGSurfaceRole>(resource->m_role);
        CBox box{popup->coordsGlobal(), resource->m_current.size};
        if (role && role->m_xdgSurface && role->m_xdgSurface->m_current.geometry.size() > Vector2D{})
            box = role->m_xdgSurface->m_current.geometry.copy().translate(popup->coordsGlobal());
        if (box.w > 0 && box.h > 0 && (box.x < source.x - 1 || box.y < source.y - 1
            || box.x + box.w > source.x + source.w + 1 || box.y + box.h > source.y + source.h + 1))
            outside = true;
    }, nullptr);
    return outside;
}

struct InputPoint {
    SP<CWLSurfaceResource> surface;
    Vector2D local;
    Vector2D root;
};

InputPoint inputPoint(const Vector2D& global, const Identity& identity, const CBox& rect, const Interaction* session = nullptr) {
    const auto window = identity.window.lock();
    if (!window || !window->wlSurface() || !window->wlSurface()->resource())
        return {};
    const auto root = window->wlSurface()->resource();
    const auto size = window->size(Desktop::View::IGeometric::GEOMETRIC_CURRENT);
    if (size.x <= 0 || size.y <= 0)
        return {};
    Vector2D point = {(global.x - rect.x) * size.x / rect.w, (global.y - rect.y) * size.y / rect.h};
    Vector2D rootPoint = point;
    if (BridgeView::xdgSurface(window))
        rootPoint += BridgeView::xdgSurface(window)->m_current.geometry.pos();
    else if (BridgeView::x11(window))
        rootPoint *= BridgeView::x11Scale(window);
    // The implicit grab keeps its exact surface until every button is released,
    // including when a text selection or slider leaves the miniature's bounds.
    if (session && !session->buttons.empty()) {
        const auto grabbed = session->grab.lock();
        return {grabbed, rootPoint - session->grabOffset, rootPoint};
    }
    if (BridgeView::popups(window)) {
        const auto sourceGlobal = window->position(Desktop::View::IGeometric::GEOMETRIC_CURRENT) + point;
        if (const auto popup = BridgeView::popups(window)->at(sourceGlobal, true)) {
            if (const auto surface = popup->resource()) {
                const auto found = surface->at(sourceGlobal - popup->coordsGlobal(), true);
                if (found.first)
                    return {found.first, found.second, rootPoint};
            }
        }
    }
    const auto found = root->at(rootPoint, true);
    return {found.first, found.second, rootPoint};
}

InputPoint inputPoint(const Vector2D& global) {
    return interaction ? inputPoint(global, interaction->identity, interaction->rect, &*interaction) : InputPoint{};
}

bool focusPoint(const Vector2D& global, uint32_t time) {
    if (!interaction)
        return false;
    const auto owner = interaction->owner;
    const auto point = inputPoint(global);
    if (!point.surface)
        return false;
    g_pSeatManager->setPointerFocus(point.surface, point.local);
    if (!currentOwner(owner))
        return false;
    g_pSeatManager->sendPointerMotion(time, point.local);
    interaction->lastLocal = point.local;
    interaction->lastGlobal = global;
    return true;
}

bool protocolDragActive() {
    return PROTO::data && PROTO::data->dndActive();
}

bool validDragIdentity(const Identity& identity) {
    const auto window = identity.window.lock();
    return window && sameWindow(identity, window.get(), true)
        && !window->m_ruleApplicator->noScreenShare().valueOrDefault()
        && !sourceHasConstraint(identity);
}

void emitDragTarget(const std::string& phase, const std::string& id = "") {
    if (++dragTargetRevision == 0)
        ++dragTargetRevision;
    postPreviewEvent("window-stash-drag-target", std::to_string(dragTargetRevision) + "," + phase + "," + id);
}

void setDragDestination(std::optional<DragDestination> destination) {
    const auto previous = dragDestination ? dragDestination->identity.id : "";
    const auto next = destination ? destination->identity.id : "";
    dragDestination = std::move(destination);
    if (dragDestination)
        dragPreviewUsed = true;
    if (previous != next)
        emitDragTarget(next.empty() ? "leave" : "enter", next);
}

void cancelPreviewDrag() {
    const bool owned = dragSource || dragDestination || dragFeedback || dragPreviewUsed;
    dragSource.reset();
    dragDestination.reset();
    dragFeedback.reset();
    dragObserved = false;
    dragPreviewUsed = false;
    if (owned && protocolDragActive() && !cancellingDrag) {
        cancellingDrag = true;
        PROTO::data->abortDndIfPresent();
        cancellingDrag = false;
    }
    if (owned)
        emitDragTarget("end");
}

void cancelSourceDrag(const std::string& id) {
    if (dragSource && dragSource->id == id)
        cancelPreviewDrag();
}

bool dragTargetAvailable(const DragTarget& target) {
    const auto monitor = target.monitor.lock();
    const auto window = target.identity ? target.identity->window.lock() : nullptr;
    return target.eligible && target.identity && window && !BridgeView::x11(window) && validDragIdentity(*target.identity)
        && monitor && State::monitorState()->contains(monitor) && monitor->m_dpmsStatus
        && sourceGeometryDetails(*target.identity).ready;
}

bool dragTargetPhysicallyVisible(const DragTarget& target, const Vector2D& global) {
    const auto monitor = target.monitor.lock();
    if (!monitor)
        return false;
    Vector2D local;
    PHLLS layer;
    const auto hit = Desktop::viewState()->hitTest();
    if (hit.layerPopupSurfaceAt(global, monitor, &local, &layer))
        return false;
    for (int level : {3, 2}) {
        const auto surface = hit.layerSurfaceAt(global, &monitor->m_layerSurfaceLayers[level], &local, &layer);
        if (surface)
            return superClickSurfaceValid(surface);
    }
    return false;
}

bool dragDestinationRegistered(const DragDestination& destination) {
    const auto found = dragTargetOwners.find(destination.owner);
    if (found == dragTargetOwners.end() || found->second.expires <= Clock::now())
        return false;
    return std::any_of(found->second.targets.begin(), found->second.targets.end(), [&](const auto& target) {
        return target.identity && target.identity->id == destination.identity.id && dragTargetAvailable(target)
            && std::abs(target.rect.x - destination.rect.x) < .01 && std::abs(target.rect.y - destination.rect.y) < .01
            && std::abs(target.rect.w - destination.rect.w) < .01 && std::abs(target.rect.h - destination.rect.h) < .01;
    });
}

struct DragHit {
    std::optional<DragDestination> destination;
    Vector2D local;
};

// Move only through ordinary preview slots on the same output. Group tiles,
// folded icons and controls keep their reserved position above the cards.
bool applyRaise(DragTargetLease& scene, const PreviewRaise& press) {
    auto front = std::find_if(scene.targets.begin(), scene.targets.end(), [&](const auto& target) {
        return target.stackable && target.monitor == press.monitor && target.identity && target.identity->id == press.id;
    });
    if (front == scene.targets.end())
        return false;
    uint32_t top = front->order;
    for (auto& target : scene.targets) {
        if (target.stackable && target.monitor == press.monitor && target.order > front->order) {
            top = std::max(top, target.order);
            --target.order;
        }
    }
    front->order = top;
    return true;
}

void raisePressedPreview() {
    const auto scene = dragTargetOwners.find(interaction->sceneOwner);
    const auto monitor = interaction->monitor.lock();
    if (scene == dragTargetOwners.end() || !scene->second.tracksStack || !monitor)
        return;
    auto& lease = scene->second;
    PreviewRaise press{++raiseRevision, interaction->identity.id, monitor};
    if (applyRaise(lease, press)) {
        // The socket delivers the press asynchronously. Keep native input and
        // real DND hit testing correct even if an old scene renewal is in flight.
        std::erase_if(lease.pendingRaises, [&](const auto& prior) {return prior.monitor == press.monitor && prior.id == press.id;});
        lease.pendingRaises.push_back(press);
    }
    postPreviewEvent("window-stash-preview-press", interaction->sceneOwner + "," + std::to_string(press.revision)
                     + "," + press.id + "," + monitor->m_name);
}

const DragTarget* frontTarget(const Vector2D& global, std::string& frontOwner) {
    const DragTarget* front = nullptr;
    const auto now = Clock::now();
    for (const auto& [owner, lease] : dragTargetOwners) {
        if (lease.expires <= now)
            continue;
        for (const auto& target : lease.targets) {
            if (!target.bounds.containsPoint(global) && std::none_of(target.excluded.begin(), target.excluded.end(),
                [&](const auto& rect) { return rect.containsPoint(global); }))
                continue;
            if (!front || target.order > front->order || (target.order == front->order && owner > frontOwner)) {
                front = &target;
                frontOwner = owner;
            }
        }
    }
    // Select foreground before eligibility. A title, cover, busy card or
    // stale frame must never expose an application behind it.
    if (!front || !front->identity || !front->eligible || !front->rect.containsPoint(global)
        || std::any_of(front->excluded.begin(), front->excluded.end(), [&](const auto& rect) { return rect.containsPoint(global); }))
        return nullptr;
    return dragTargetPhysicallyVisible(*front, global) ? front : nullptr;
}

DragHit dragHitAt(const Vector2D& global) {
    if (!dragDropSupported || reloadPending || cancellingDrag || g_pSessionLockManager->isSessionLocked()
        || hasExclusiveKeyboardLayer())
        return {};
    std::string frontOwner;
    const auto front = frontTarget(global, frontOwner);
    if (!front || !dragTargetAvailable(*front))
        return {};
    const auto identity = *front->identity;
    const auto window = identity.window.lock();
    const auto root = window->wlSurface() ? window->wlSurface()->resource() : nullptr;
    if (!root || !root->m_mapped)
        return {};
    const auto size = window->size(Desktop::View::IGeometric::GEOMETRIC_CURRENT);
    if (size.x <= 0 || size.y <= 0)
        return {};
    Vector2D point{(global.x - front->rect.x) * size.x / front->rect.w,
                   (global.y - front->rect.y) * size.y / front->rect.h};
    if (BridgeView::xdgSurface(window))
        point += BridgeView::xdgSurface(window)->m_current.geometry.pos();
    else if (BridgeView::x11(window))
        point *= BridgeView::x11Scale(window);
    const auto found = root->at(point, true);
    if (!found.first)
        return {};
    return {DragDestination{identity, front->rect, frontOwner, found.first}, found.second};
}

bool pendingAlwaysHandoff(const EndedInteraction& ended) {
    return !ended.sceneOwner.empty() && ended.restoreRequested && !ended.handedOff && ended.handoffDeadline > Clock::now();
}

const DragTarget* alwaysTarget(const Vector2D& position, std::string& owner, const DragTarget** candidate = nullptr) {
    if (dragTargetOwners.empty() || (interaction && interaction->sceneOwner.empty())
        || std::none_of(dragTargetOwners.begin(), dragTargetOwners.end(), [](const auto& entry) { return entry.second.always.has_value(); })
        || endingInteraction || reloadPending
        || !ordinaryButtons.empty() || !releasedButtons.empty() || hasExclusiveKeyboardLayer()
        || g_pSessionLockManager->isSessionLocked() || g_pInputManager->isConstrained()
        || g_layoutManager->dragController()->target() || protocolDragActive())
        return nullptr;
    const auto target = frontTarget(position, owner);
    if (candidate)
        *candidate = target;
    if (!target || !dragTargetOwners.at(owner).always || !validDragIdentity(*target->identity)
        || !sourceGeometryDetails(*target->identity).ready)
        return nullptr;
    const auto monitor = target->monitor.lock();
    const auto window = target->identity->window.lock();
    if (!monitor || !monitor->m_dpmsStatus || !State::monitorState()->contains(monitor)
        || (g_pSeatManager->m_seatGrab && g_pSeatManager->m_seatGrab->m_pointer && !ownsPopupGrab(window)))
        return nullptr;
    if (std::any_of(endedInteractions.begin(), endedInteractions.end(), [&](const auto& ended) {
        return ended.id == target->identity->id && pendingAlwaysHandoff(ended);
    }))
        return nullptr;
    return target;
}

PHLMONITOR alwaysPointerMonitor(const Vector2D& position) {
    std::string owner;
    const auto target = alwaysTarget(position, owner);
    return target ? target->monitor.lock() : nullptr;
}

bool sameHoverTarget(const std::string& owner, const DragTarget* target) {
    return alwaysHover && target && alwaysHover->owner == owner
        && alwaysHover->identity.id == target->identity->id && alwaysHover->monitor == target->monitor;
}

void setAlwaysHover(const std::string& owner, const DragTarget* target) {
    if (sameHoverTarget(owner, target))
        return;
    if (!alwaysHover && !target)
        return;
    const auto previous = alwaysHover ? alwaysHover->owner : "";
    alwaysHover = target ? std::optional<HoverTarget>{{owner, *target->identity, target->monitor}} : std::nullopt;
    if (previous != owner)
        notifyAlways(previous);
    if (target || previous == owner)
        notifyAlways(owner);
}

void releaseAlwaysHover() {
    if (!alwaysHover)
        return;
    const auto previous = alwaysHover->identity;
    setAlwaysHover("", nullptr);
    if (!g_pSeatManager || !g_pInputManager || (interaction && !interaction->buttons.empty())
        || protocolDragActive() || !surfaceOwnedBy(previous, g_pSeatManager->m_state.pointerFocus.lock()))
        return;
    g_pSeatManager->setPointerFocus(nullptr, {});
    if (g_pSessionLockManager->isSessionLocked() || !ordinaryButtons.empty() || !managementButtons.empty() || superClickGesture)
        return;
#if STASH_HYPRLAND_057
    g_pInputManager->refocusPointer();
#else
    g_pInputManager->simulateMouseMovement();
#endif
}

void startInteraction(const Identity& identity, const std::string& owner, const InputPolicy& policy) {
    if (!policy.constrainFullscreen)
        clearConstrainedFullscreen(identity.id);
    interaction.emplace();
    interaction->owner = owner;
    interaction->identity = identity;
    interaction->previousWindow = Desktop::focusState()->window();
    interaction->previousSurface = g_pSeatManager->m_state.keyboardFocus;
    interaction->keyboardSurface = identity.window->wlSurface()->resource();
    for (const auto& window : Desktop::windowState()->windows())
        if (BridgeView::mappedWindow(window))
            interaction->initialWindows.insert(BridgeView::stableId(window));
    interaction->fps = policy.fps;
    interaction->keyboard = policy.keyboard && !identity.window->m_ruleApplicator->noFocus().valueOrDefault();
    interaction->constrainFullscreen = policy.constrainFullscreen;
    interaction->exitSymbol = policy.exitSymbol;
    interaction->exitModifiers = policy.exitModifiers;
}

void startAlwaysInteraction(const DragTarget& target, const std::string& owner) {
    const auto& lease = dragTargetOwners.at(owner);
    const auto policy = *lease.always;
    if (policy.constrainFullscreen && fullscreenWindows.size() >= MAX_WINDOWS && !fullscreenWindows.contains(target.identity->id))
        return;
    startInteraction(*target.identity, owner.substr(0, 16) + std::format("{:016x}", ++alwaysSession), policy);
    interaction->sceneOwner = owner;
    interaction->followPointer = policy.followPointer;
    interaction->rect = target.rect;
    interaction->monitor = target.monitor;
    interaction->excludeRects = target.excluded;
    interaction->expires = lease.expires;
    notifyAlways(owner);
}

void renewAlwaysInteraction(const std::string& owner) {
    if (!interaction || interaction->sceneOwner != owner)
        return;
    const auto lease = dragTargetOwners.find(owner);
    if (lease != dragTargetOwners.end() && lease->second.always) {
        const auto& targets = lease->second.targets;
        const auto target = std::find_if(targets.begin(), targets.end(), [&](const auto& entry) {
            return entry.eligible && entry.identity && entry.identity->id == interaction->identity.id
                && entry.monitor == interaction->monitor && sameWindow(*entry.identity, interaction->identity.window.lock().get(), true);
        });
        if (target != targets.end()) {
            interaction->rect = target->rect;
            interaction->excludeRects = target->excluded;
            interaction->expires = lease->second.expires;
            return;
        }
    }
    endInteraction("preview-unavailable");
}

bool consumeDragActivation(const PHLWINDOW& candidate, bool explicitFocus) {
    if (explicitFocus || !candidate || reloadPending || g_pSessionLockManager->isSessionLocked())
        return false;
    if (protocolDragActive()) {
        if (dragSource && validDragIdentity(*dragSource) && sameWindow(*dragSource, candidate.get(), true))
            return true;
        if (dragDestination && validDragIdentity(dragDestination->identity) && sameWindow(dragDestination->identity, candidate.get(), true))
            return true;
    }
    return dragFeedback && dragFeedback->expires > Clock::now()
        && validDragIdentity(dragFeedback->identity) && sameWindow(dragFeedback->identity, candidate.get(), true);
}

void synchronizeDrag() {
    const auto now = Clock::now();
    std::erase_if(dragTargetOwners, [&](const auto& item) { return item.second.expires <= now; });
    if (dragFeedback && (dragFeedback->expires <= now || !validDragIdentity(dragFeedback->identity)
        || !dragTargetOwners.contains(dragFeedback->owner))) {
        dragFeedback.reset();
        if (!dragDestination)
            emitDragTarget("leave");
    }
    const bool dragging = protocolDragActive();
    if (dragObserved && !dragging) {
        dragSource.reset();
        dragDestination.reset();
        dragPreviewUsed = false;
        emitDragTarget("end", dragFeedback ? dragFeedback->identity.id : "");
    }
    dragObserved = dragging;
    if ((dragSource && !validDragIdentity(*dragSource))
        || (dragDestination && !dragDestinationRegistered(*dragDestination)))
        cancelPreviewDrag();
}

void dragPointerFocus(CSeatManager* seat, SP<CWLSurfaceResource> surface, const Vector2D& local) {
    using Original = void (*)(CSeatManager*, SP<CWLSurfaceResource>, const Vector2D&);
    if (protocolDragActive() && !startingDrag && !cancellingDrag) {
        if (!surface) {
            setDragDestination(std::nullopt);
            dragFeedback.reset();
            // During DND normal pointer focus is already null, so the seat's
            // early-return would otherwise retain the last hidden destination.
            if (dragPreviewUsed && seat->m_state.dndPointerFocus) {
                seat->m_state.dndPointerFocus.reset();
                seat->m_events.dndPointerFocusChange.emit();
            }
            reinterpret_cast<Original>(dragFocusHook->m_original)(seat, surface, local);
            return;
        }
        if (superClickSurfaceValid(surface)) {
            const auto hit = dragHitAt(g_pInputManager->getMouseCoordsInternal());
            if (hit.destination) {
                setDragDestination(hit.destination);
                reinterpret_cast<Original>(dragFocusHook->m_original)(seat, hit.destination->surface.lock(), hit.local);
                return;
            }
        }
        setDragDestination(std::nullopt);
    }
    reinterpret_cast<Original>(dragFocusHook->m_original)(seat, surface, local);
}

void dragEnter(CWLDataDeviceResource* device, uint32_t serial, SP<CWLSurfaceResource> surface, const Vector2D& local, SP<IDataOffer> offer) {
    using Original = void (*)(CWLDataDeviceResource*, uint32_t, SP<CWLSurfaceResource>, const Vector2D&, SP<IDataOffer>);
    if (protocolDragActive() && dragDestination && dragDestination->surface.lock() == surface) {
        const auto hit = dragHitAt(g_pInputManager->getMouseCoordsInternal());
        if (!hit.destination || hit.destination->identity.id != dragDestination->identity.id || hit.destination->surface.lock() != surface) {
            cancelPreviewDrag();
            return;
        }
        reinterpret_cast<Original>(dragEnterHook->m_original)(device, serial, surface, hit.local, offer);
        return;
    }
    reinterpret_cast<Original>(dragEnterHook->m_original)(device, serial, surface, local, offer);
}

// Optimized Hyprland builds can inline CWLDataDeviceResource::sendMotion.
// Translate coordinates at the Wayland sender shared by both dispatch paths.
void dragMotion(CWlDataDevice* device, uint32_t time, wl_fixed_t x, wl_fixed_t y) {
    using Original = decltype(&dragMotion);
    if (protocolDragActive() && dragDestination) {
        const auto surface = g_pSeatManager->m_state.dndPointerFocus.lock();
        if (surface && dragDestination->surface.lock() == surface && device->client() == surface->client()) {
            const auto hit = dragHitAt(g_pInputManager->getMouseCoordsInternal());
            if (!hit.destination || hit.destination->identity.id != dragDestination->identity.id || hit.destination->surface.lock() != surface)
                return; // Normal hit-testing will select the next real destination.
            x = wl_fixed_from_double(hit.local.x);
            y = wl_fixed_from_double(hit.local.y);
        }
    }
    reinterpret_cast<Original>(dragMotionHook->m_original)(device, time, x, y);
}

void dragFinish(CWLDataDeviceProtocol* protocol) {
    using Original = void (*)(CWLDataDeviceProtocol*);
    if (protocolDragActive() && dragDestination) {
        const auto surface = g_pSeatManager->m_state.dndPointerFocus.lock();
        const auto hit = dragHitAt(g_pInputManager->getMouseCoordsInternal());
        if (!surface || !hit.destination || hit.destination->identity.id != dragDestination->identity.id
            || hit.destination->surface.lock() != surface) {
            cancelPreviewDrag();
            return;
        }
        // Refresh after a genuine drop attempt, including a client rejection.
        // Optimized compositor builds can inline the data-device sendDrop
        // method, so the verified protocol boundary owns this feedback.
        dragFeedback = DragFeedback{dragDestination->identity, Clock::now() + std::chrono::milliseconds(1500), dragDestination->owner};
        if (++dragDropRevision == 0)
            ++dragDropRevision;
        emitDragTarget("drop", dragDestination->identity.id);
    } else if (protocolDragActive() && dragPreviewUsed && !g_pSeatManager->m_state.dndPointerFocus) {
        cancelPreviewDrag();
        return;
    }
    // Validate before entering dropDrag. Its caller dereferences focusedDevice
    // after sendDrop; aborting from that lower hook would invalidate the frame.
    reinterpret_cast<Original>(dragFinishHook->m_original)(protocol);
}

void dragStart(CWLDataDeviceProtocol* protocol, WP<CWLDataSourceResource> source, SP<CWLSurfaceResource> icon, SP<CWLSurfaceResource> origin) {
    using Original = void (*)(CWLDataDeviceProtocol*, WP<CWLDataSourceResource>, SP<CWLSurfaceResource>, SP<CWLSurfaceResource>);
    dragSource.reset();
    dragDestination.reset();
    dragFeedback.reset();
    dragPreviewUsed = false;
    if (interaction && !interaction->buttons.empty() && validDragIdentity(interaction->identity)
        && surfaceOwnedBy(interaction->identity, origin))
        dragSource = interaction->identity;
    if (dragSource)
        dragPreviewUsed = true;
    if (dragSource) {
        const auto hit = dragHitAt(g_pInputManager->getMouseCoordsInternal());
        if (hit.destination && hit.destination->identity.id == dragSource->id)
            setDragDestination(hit.destination);
    }
    startingDrag = true;
    reinterpret_cast<Original>(dragStartHook->m_original)(protocol, source, icon, origin);
    startingDrag = false;
    dragObserved = protocolDragActive();
    synchronize();
}

bool superClickBlocked() {
    return endingInteraction || reloadPending || g_pSessionLockManager->isSessionLocked()
        || hasExclusiveKeyboardLayer() || g_pInputManager->isConstrained()
        || g_layoutManager->dragController()->target()
        || !releasedButtons.empty() || !managementButtons.empty() || !ordinaryButtons.empty()
        || (interaction && !interaction->buttons.empty())
#if STASH_HYPRLAND_057
        || std::ranges::any_of(Keybinds::mgr()->inputState().pressed(), [](const auto& input) {
            return input.key.event && input.key.event->starts_with("mouse:");
        })
#else
        || std::any_of(g_pKeybindManager->m_pressedKeys.begin(), g_pKeybindManager->m_pressedKeys.end(),
            [](const auto& key) { return key.keyName.starts_with("mouse:"); })
#endif
        || (g_pSeatManager->m_seatGrab && g_pSeatManager->m_seatGrab->m_pointer);
}

bool superClickSurfaceValid(const SP<CWLSurfaceResource>& surface) {
    const auto owner = Desktop::View::CWLSurface::fromResource(surface);
    const auto layer = owner ? Desktop::View::CLayerSurface::fromView(owner->view()) : nullptr;
    return surface && surface->m_mapped && layer && BridgeView::activeLayer(layer)
        && layer->m_namespace == "omarchy-window-stash-interactive-previews"
        && layer->wlSurface() && layer->wlSurface()->resource() == surface;
}

SP<CWLSurfaceResource> superClickSurface() {
    if (superClickBlocked())
        return nullptr;
    const auto focus = g_pSeatManager->m_state.pointerFocus.lock();
    if (superClickSurfaceValid(focus))
        return focus;
    const auto position = g_pInputManager->getMouseCoordsInternal();
    auto monitor = alwaysPointerMonitor(position);
    if (!monitor && contentHit(position) && validateInteraction())
        monitor = interaction->monitor.lock();
    if (!monitor)
        return nullptr;
    // Application input redirects seat focus to a hidden source. Resolve the
    // physical layer under the cursor again rather than trusting its rectangle
    // or selecting a preview behind another layer/popup.
    Vector2D local;
    PHLLS layer;
    const auto hit = Desktop::viewState()->hitTest();
    if (hit.layerPopupSurfaceAt(position, monitor, &local, &layer))
        return nullptr;
    for (int level : {3, 2}) {
        const auto surface = hit.layerSurfaceAt(position, &monitor->m_layerSurfaceLayers[level], &local, &layer);
        if (surface)
            return superClickSurfaceValid(surface) ? surface : nullptr;
    }
    return nullptr;
}

void emitSuperClick(const SuperClickGesture& gesture, const std::string& phase, const Vector2D& position) {
    postPreviewEvent(gesture.button == 273 ? "window-stash-super-resize" : "window-stash-super-click",
        std::to_string(gesture.serial) + "," + phase + "," + std::to_string(position.x) + "," + std::to_string(position.y));
}

void clearResizeCursor() {
    if (!resizeCursorSerial)
        return;
    resizeCursorSerial = 0;
    resizeCursorShape.clear();
    if (Pointer::Cursor::overrideController)
        Pointer::Cursor::overrideController->unsetOverride(Pointer::Cursor::CURSOR_OVERRIDE_WINDOW_EDGE);
}

bool setResizeCursor(uint32_t serial, const std::string& corner) {
    if (!superClickGesture || superClickGesture->serial != serial)
        return false;
    if (corner.empty()) {
        // A cancelled frontend request cannot be revived by an earlier
        // one-shot process that reaches the compositor after this clear.
        superClickGesture->resizeCursorDeclined = true;
        clearResizeCursor();
        return true;
    }
    if (superClickGesture->cancelled || superClickGesture->resizeCursorDeclined
        || (superClickGesture->button != 272 && superClickGesture->button != 273)
        || superClickBlocked() || !superClickSurfaceValid(superClickGesture->surface.lock())
        || !Pointer::Cursor::overrideController)
        return false;
    std::string shape;
    if (corner == "move" && superClickGesture->button == 272)
        shape = "grabbing";
    else if (corner == "top-left" || corner == "bottom-right")
        shape = "nwse-resize";
    else if (corner == "top-right" || corner == "bottom-left")
        shape = "nesw-resize";
    else
        return false;
    if (resizeCursorSerial == serial)
        return resizeCursorShape == shape;
    resizeCursorSerial = serial;
    resizeCursorShape = shape;
    Pointer::Cursor::overrideController->setOverride(shape, Pointer::Cursor::CURSOR_OVERRIDE_WINDOW_EDGE);
    return resizeCursorSerial == serial && superClickGesture && !superClickGesture->cancelled;
}

void cancelSuperClick() {
    // Retain the filter until the physical release. The consuming press never
    // entered Qt, a source application, or the window-manager mouse bindings.
    if (superClickGesture)
        superClickGesture->cancelled = true;
    clearResizeCursor();
}

void superClickMotion(const Vector2D& position, bool report = false) {
    if (!superClickGesture || superClickGesture->cancelled)
        return;
    auto& gesture = *superClickGesture;
    gesture.maximumDisplacement = std::max(gesture.maximumDisplacement,
        std::hypot(position.x - gesture.position.x, position.y - gesture.position.y));
    const auto surface = gesture.surface.lock();
    if (!surface || superClickBlocked() || !superClickSurfaceValid(surface)) {
        cancelSuperClick();
        return;
    }
    // The physical press belongs to this exact layer until release, even if a
    // fast corner drag outruns its input region. Focus loss still invalidates a
    // click; Qt's pinned move or resize target owns the continuing motion stream.
    if (g_pSeatManager->m_state.pointerFocus.lock() != surface)
        gesture.clickCancelled = true;
    if (report)
        emitSuperClick(gesture, "move", position);
}

bool superClickButton(const IPointer::SButtonEvent& event, Event::SCallbackInfo& info) {
    if ((event.button != 272 && event.button != 273) || (superClickGesture && event.button != superClickGesture->button)) {
        if (event.state == WL_POINTER_BUTTON_STATE_PRESSED)
            cancelSuperClick();
        return false;
    }
    const auto position = g_pInputManager->getMouseCoordsInternal();
    if (event.state == WL_POINTER_BUTTON_STATE_RELEASED && superClickGesture) {
        superClickMotion(position);
        const auto gesture = *superClickGesture;
        superClickGesture.reset();
        clearResizeCursor();
        info.cancelled = true;
        emitSuperClick(gesture, gesture.cancelled ? "cancel"
            : gesture.maximumDisplacement > 6 ? "drag-release" : gesture.clickCancelled ? "cancel" : "release", position);
        return true;
    }
    if (event.state != WL_POINTER_BUTTON_STATE_PRESSED || info.cancelled)
        return false;
    if (superClickGesture) {
        cancelSuperClick();
        info.cancelled = true;
        return true;
    }
    // Ignore Caps/NumLock; another actual modifier makes this an ordinary
    // desktop gesture. Query the compositor, since non-focusing layer surfaces
    // do not receive reliable keyboard-modifier updates through Qt.
    if ((static_cast<uint32_t>(g_pInputManager->getModsFromAllKBs()) & 77U) != 64U)
        return false;
    const auto surface = superClickSurface();
    if (!surface)
        return false;
    if (++superClickSerial == 0)
        ++superClickSerial;
    superClickGesture = SuperClickGesture{superClickSerial, surface, position};
    superClickGesture->button = event.button;
    info.cancelled = true;
    emitSuperClick(*superClickGesture, "press", position);
    return true;
}

bool managementButton(const IPointer::SButtonEvent& event, Event::SCallbackInfo& info) {
    if (!managementButtons.empty()) {
        if (event.state == WL_POINTER_BUTTON_STATE_PRESSED)
            managementButtons.insert(event.button);
        else
            managementButtons.erase(event.button);
        return true; // Do not consume Qt's ordinary press/release sequence.
    }
    if (info.cancelled || event.state != WL_POINTER_BUTTON_STATE_PRESSED || superClickGesture
        || reloadPending || !releasedButtons.empty() || !interaction || !interaction->buttons.empty()
        || !managementHit(g_pInputManager->getMouseCoordsInternal())
        || !superClickSurfaceValid(g_pSeatManager->m_state.pointerFocus.lock()))
        return false;
    managementButtons.insert(event.button);
    return true;
}

const DragTarget* updateHoverFocus(const Vector2D& global, std::string& scene, bool pointerEntry = true) {
    const DragTarget* candidate = nullptr;
    auto target = alwaysTarget(global, scene, &candidate);
    if (!pointerEntry && candidate && (!pendingHoverEntry || scene != pendingHoverEntry->owner || candidate->identity->id != pendingHoverEntry->id)) {
        pendingHoverEntry.reset();
        return target;
    }
    if (pointerEntry) {
        // Keep a real entry while the shell publishes policy, geometry or a
        // new frame. A stationary pointer will not send another motion event.
        if (candidate)
            pendingHoverEntry = {scene, candidate->identity->id, global};
        else if (interaction && interaction->followPointer)
            pendingHoverEntry = {interaction->sceneOwner, "", global}; // Finish leaving once a held chord is released.
        else
            pendingHoverEntry.reset();
        if (yieldedHoverFocus && (!yieldedHoverFocus->rect.containsPoint(global) || (target
                && (target->identity->id != yieldedHoverFocus->id || target->monitor != yieldedHoverFocus->monitor
                    || scene != yieldedHoverFocus->owner))))
            yieldedHoverFocus.reset();
    }
    if ((!interaction || !interaction->followPointer) && (!target || !dragTargetOwners.at(scene).always->followPointer))
        return target;
    if (g_pSeatManager->m_seatGrab || !ordinaryButtons.empty() || !releasedButtons.empty()
        || !managementButtons.empty() || superClickGesture || protocolDragActive() || cancellingDrag
        || !g_pInputManager->getKeysFromAllKBs().empty() || (static_cast<uint32_t>(g_pInputManager->getModsFromAllKBs()) & 77U)
        || (interaction && (!interaction->buttons.empty() || !interaction->keys.empty())))
        return target;
    if (interaction && interaction->followPointer && (!target || interaction->sceneOwner != scene
            || interaction->identity.id != target->identity->id || interaction->monitor != target->monitor)) {
        endInteraction("pointer-left");
        target = alwaysTarget(global, scene);
    }
    if (!target || !dragTargetOwners.at(scene).always->followPointer) {
        if (pendingHoverEntry && pendingHoverEntry->id.empty())
            pendingHoverEntry.reset();
        return target;
    }
    const bool yielded = yieldedHoverFocus && yieldedHoverFocus->owner == scene
        && yieldedHoverFocus->id == target->identity->id && yieldedHoverFocus->monitor == target->monitor;
    if (yielded || target->identity->window->m_ruleApplicator->noFocus().valueOrDefault()) {
        pendingHoverEntry.reset();
        return target;
    }
    if (!interaction)
        startAlwaysInteraction(*target, scene);
    if (interaction && interaction->followPointer && interaction->sceneOwner == scene
        && interaction->identity.id == target->identity->id && interaction->monitor == target->monitor) {
        if (!interaction->keyboardFocused) {
            acquireKeyboard();
            target = alwaysTarget(global, scene);
        }
        if (interaction && interaction->keyboardFocused)
            pendingHoverEntry.reset();
    }
    return target;
}

void retryPendingHover() {
    if (!pendingHoverEntry || endingInteraction || reloadPending)
        return;
    const auto lease = dragTargetOwners.find(pendingHoverEntry->owner);
    if (lease == dragTargetOwners.end() || !lease->second.always || !lease->second.always->followPointer)
        return;
    const auto position = g_pInputManager->getMouseCoordsInternal();
    if (position.distanceSq(pendingHoverEntry->position) > 2) {
        pendingHoverEntry.reset();
        return;
    }
    std::string scene;
    if (const auto target = updateHoverFocus(position, scene, false))
        setAlwaysHover(scene, target);
}

void mouseMove(const Vector2D& global, Event::SCallbackInfo& info) {
    routedPointer.reset();
    if (endingInteraction || protocolDragActive() || cancellingDrag)
        return; // The compositor owns real DND hit-testing and data-device motion.
    superClickMotion(global, true);
    if (!managementButtons.empty() || superClickGesture) {
        // Once Qt accepted a resize, its IPC gesture stream owns motion.
        // Ordinary edge-hover processing must not replace the cursor when
        // this physical drag leaves the preview's previous input mask.
        if (superClickGesture && resizeCursorSerial == superClickGesture->serial)
            info.cancelled = true;
        return;
    }
    if (!interaction || interaction->buttons.empty()) {
        std::string scene;
        const auto target = updateHoverFocus(global, scene);
        setAlwaysHover(scene, target);
        if (target) {
            const auto point = inputPoint(global, *target->identity, target->rect);
            if (point.surface) {
                info.cancelled = true;
                routedPointer = global;
                g_pSeatManager->setPointerFocus(point.surface, point.local);
                if (g_pSeatManager->m_state.pointerFocus.lock() != point.surface)
                    return;
                g_pSeatManager->sendPointerMotion(eventTime(), point.local);
                g_pSeatManager->sendPointerFrame();
            }
            return;
        }
        if (interaction && !interaction->sceneOwner.empty())
            return; // Normal compositor motion over chrome or a different surface.
    }
    if (!validateInteraction() || (!contentHit(global) && interaction->buttons.empty()))
        return;
    const auto owner = interaction->owner;
    info.cancelled = true;
    routedPointer = global;
    if (!focusPoint(global, eventTime())) {
        if (currentOwner(owner))
            endInteraction("surface-unavailable");
        return;
    }
    g_pSeatManager->sendPointerFrame();
    ++interaction->motionEvents;
}

void mouseButton(const IPointer::SButtonEvent& event, Event::SCallbackInfo& info) {
    // A real desktop press retains its implicit grab when entering a preview.
    // Preview-owned presses are cancelled below before the compositor sees them.
    struct TrackButton {
        const IPointer::SButtonEvent& event;
        Event::SCallbackInfo& info;
        ~TrackButton() {
            if (event.state == WL_POINTER_BUTTON_STATE_RELEASED)
                ordinaryButtons.erase(event.button);
            else if (!info.cancelled)
                ordinaryButtons.insert(event.button);
        }
    } track{event, info};
    if (protocolDragActive() || cancellingDrag) {
        if (interaction && event.state == WL_POINTER_BUTTON_STATE_RELEASED) {
            interaction->buttons.erase(event.button);
            if (interaction->buttons.empty())
                interaction->grab.reset();
        }
        return; // Never swallow the physical release used by the real data device.
    }
    if (superClickButton(event, info))
        return;
    if (managementButton(event, info) || superClickGesture)
        return;
    if (event.state == WL_POINTER_BUTTON_STATE_RELEASED && releasedButtons.erase(event.button)) {
        info.cancelled = true;
        return;
    }
    const auto position = g_pInputManager->getMouseCoordsInternal();
    const bool pressed = event.state == WL_POINTER_BUTTON_STATE_PRESSED;
    if (pressed && (!interaction || interaction->buttons.empty())) {
        pendingHoverEntry.reset();
        std::string scene;
        auto target = alwaysTarget(position, scene);
        if (target) {
            yieldedHoverFocus.reset();
            setAlwaysHover(scene, target);
        } else
            releaseAlwaysHover();
        if (target && interaction && (interaction->sceneOwner != scene || interaction->identity.id != target->identity->id
                || interaction->monitor != target->monitor)) {
            endInteraction("replaced");
            target = alwaysTarget(position, scene); // Ending may dismiss a popup or change the scene.
            setAlwaysHover(scene, target);
        }
        if (target && !interaction)
            startAlwaysInteraction(*target, scene);
        if (!target && interaction && !interaction->sceneOwner.empty()) {
            endInteraction("outside-click");
            return;
        }
    }
    if (!validateInteraction())
        return;
    if (!contentHit(position) && interaction->buttons.empty()) {
        // These rectangles belong to our own management controls. Their Qt
        // press/release sequence must complete before the selected action ends
        // interaction; ending on press would change the button under the click.
        if (event.state == WL_POINTER_BUTTON_STATE_PRESSED && !managementHit(position))
            endInteraction("outside-click");
        return;
    }
    const auto owner = interaction->owner;
    if (!pressed && !interaction->buttons.contains(event.button))
        return; // Never retarget a press delivered through another surface.
    info.cancelled = true;
    routedPointer = position.floor();
    const auto undelivered = [&] {
        if (pressed)
            releasedButtons.insert(event.button);
        else
            releasedButtons.erase(event.button);
    };
    auto point = inputPoint(position);
    if (!point.surface) {
        endInteraction("surface-unavailable");
        undelivered();
        return;
    }
    if (pressed) {
        if (interaction->buttons.size() >= 16) {
            undelivered();
            return;
        }
        if (const auto monitor = interaction->monitor.lock())
            Desktop::focusState()->rawMonitorFocus(monitor);
        if (!currentOwner(owner)) {
            undelivered();
            return;
        }
        if (interaction->keyboard && !interaction->keyboardFocused)
            acquireKeyboard();
        if (!currentOwner(owner)) {
            undelivered();
            return;
        }
    }
    g_pSeatManager->setPointerFocus(point.surface, point.local);
    if (!currentOwner(owner)) {
        undelivered();
        return;
    }
    g_pSeatManager->sendPointerMotion(event.timeMs, point.local);
    interaction->lastLocal = point.local;
    interaction->lastGlobal = position;
    if (pressed) {
        if (interaction->buttons.empty()) {
            if (!interaction->sceneOwner.empty())
                raisePressedPreview();
            interaction->grab = point.surface;
            interaction->grabOffset = point.root - point.local;
        }
        const bool newPress = interaction->buttons.insert(event.button).second;
        if (newPress && !interaction->keyboard) {
            interaction->pointerActivationAllowance = POINTER_ACTIVATION_CREDITS;
            interaction->pointerActivationDeadline = Clock::now() + std::chrono::milliseconds(500);
        }
    }
    g_pSeatManager->sendPointerButton(event.timeMs, event.button, event.state);
    g_pSeatManager->sendPointerFrame();
    if (event.state == WL_POINTER_BUTTON_STATE_RELEASED) {
        const bool matchingRelease = interaction->buttons.erase(event.button) != 0;
        if (matchingRelease && !interaction->keyboard) {
            interaction->pointerActivationAllowance = POINTER_ACTIVATION_CREDITS;
            interaction->pointerActivationDeadline = Clock::now() + std::chrono::milliseconds(500);
        }
        if (interaction->buttons.empty())
            interaction->grab.reset();
    }
    ++interaction->buttonEvents;
    if (!pressed && interaction->followPointer && interaction->buttons.empty() && !protocolDragActive()) {
        std::string scene;
        const auto target = updateHoverFocus(position, scene);
        setAlwaysHover(scene, target);
    }
}

void mouseAxis(const IPointer::SAxisEvent& event, Event::SCallbackInfo& info) {
    if (info.cancelled || !managementButtons.empty() || superClickGesture || protocolDragActive())
        return;
    const auto position = g_pInputManager->getMouseCoordsInternal();
    if (event.axis == WL_POINTER_AXIS_VERTICAL_SCROLL
        && (static_cast<uint32_t>(g_pInputManager->getModsFromAllKBs()) & 77U) == 64U && superClickSurface()) {
        // Consume the gesture before either the application or a desktop
        // workspace binding sees it. Keep fractional high-resolution steps.
        info.cancelled = true;
        const double steps = event.deltaDiscrete ? -double(event.deltaDiscrete) / 120.0 : -event.delta / 15.0;
        if (std::isfinite(steps) && steps != 0) {
            // Release the Always input owner before the shell requests a
            // resize. Its asynchronous scene update can arrive too late.
            if (interaction && !interaction->sceneOwner.empty()) {
                std::string scene;
                const auto target = alwaysTarget(position, scene);
                if (target && scene == interaction->sceneOwner && target->identity->id == interaction->identity.id)
                    endInteraction("preview-resize");
            }
            postPreviewEvent("window-stash-super-zoom", std::to_string(std::clamp(steps, -8.0, 8.0))
                + "," + std::to_string(position.x) + "," + std::to_string(position.y));
        }
        return;
    }
    std::string scene;
    const auto target = interaction && !interaction->buttons.empty() ? nullptr : alwaysTarget(position, scene);
    if (target)
        setAlwaysHover(scene, target);
    else if (!validateInteraction() || (interaction->buttons.empty()
             && (!interaction->sceneOwner.empty() || !contentHit(position))))
        return;
    const auto point = target ? inputPoint(position, *target->identity, target->rect) : inputPoint(position);
    if (!point.surface)
        return;
    const auto owner = interaction && (!target || target->identity->id == interaction->identity.id) ? interaction->owner : "";
    info.cancelled = true;
    // A wheel frame is an axis frame, not a newly synthesized mouse movement.
    // Flush a changed focus before delivering its first axis; stable focus must
    // retain the same event ordering as the compositor's ordinary wheel path.
    if (g_pSeatManager->m_state.pointerFocus != point.surface) {
        g_pSeatManager->setPointerFocus(point.surface, point.local);
        if (g_pSeatManager->m_state.pointerFocus != point.surface)
            return;
        g_pSeatManager->sendPointerMotion(event.timeMs, point.local);
        g_pSeatManager->sendPointerFrame();
    }
    const auto discrete = event.deltaDiscrete == 0 ? 0 : (event.deltaDiscrete > 0 ? 1 : -1);
    g_pSeatManager->sendPointerAxis(event.timeMs, event.axis, event.delta, discrete, event.deltaDiscrete,
                                  event.source, event.relativeDirection);
    g_pSeatManager->sendPointerFrame();
    if (currentOwner(owner)) {
        interaction->lastLocal = point.local;
        interaction->lastGlobal = position;
        interaction->lastAxisDelta = event.delta;
        interaction->lastAxisDiscrete = event.deltaDiscrete;
        interaction->lastAxisSource = event.source;
        ++interaction->axisEvents;
    }
}

void suspend(CWindow* window, bool requested) {
    if (requested && leased(window)) {
        requested = false;
        ++preventedSuspends;
    }
    using Original = void (*)(CWindow*, bool);
    reinterpret_cast<Original>(suspendHook->m_original)(window, requested);
}

void naturalSuspension(const Identity& identity) {
    const auto window = identity.window.lock();
    // A weak handle plus PID and stable ID prevents address reuse from ever
    // changing a replacement window, including during release or unload.
    if (window && sameWindow(identity, window.get(), false))
        window->setSuspended(window->isHidden() || !window->m_workspace || !BridgeView::visible(window->m_workspace));
}

void presentWindow(const PHLWINDOW& window, const PHLMONITOR& monitor) {
    if (!window || !monitor || !leased(window.get()) || !window->wlSurface() || !window->wlSurface()->resource())
        return;
    // Protocol callbacks can be reentrant. Recheck the lease on every surface.
    const auto feedback = [&](SP<CWLSurfaceResource> surface, const Vector2D&, void*) {
        if (!leased(window.get()))
            return;
        surface->m_stateQueue.unlockFirst(LOCK_REASON_FENCE | LOCK_REASON_FIFO | LOCK_REASON_TIMER);
        // Capture itself can already have acknowledged this commit.
        if (!surface->m_current.presentationFeedbacks.empty())
            surface->presentFeedback(Time::steadyNow(), monitor, true);
        else if (!surface->m_current.callbacks.empty())
            surface->frame(Time::steadyNow());
    };
    window->wlSurface()->resource()->breadthfirst(feedback, nullptr);
    // XDG popups are independent of the source's wl_subsurface tree.
    if (interaction && interaction->identity.window == window && BridgeView::popups(window)) {
        BridgeView::popups(window)->breadthfirst([&](SP<Desktop::View::CPopup> popup, void*) {
            if (!popup || !BridgeView::mappedPopup(popup) || !popup->wlSurface() || !popup->wlSurface()->resource())
                return;
            popup->wlSurface()->resource()->breadthfirst(feedback, nullptr);
            ++popupFrames;
        }, nullptr);
    }
    ++frames;
}

// Hyprland also emits layoutChanged on a refresh-only modeset, sometimes
// twice. Keep input only when every output still maps the same rectangles.
struct OutputLayout {
    PHLMONITORREF output, mirror;
    CBox bounds, usable;
    Vector2D pixels;
    float scale;
    wl_output_transform transform;
    bool powered;
    bool operator==(const OutputLayout&) const = default;
};

std::vector<OutputLayout> outputLayout() {
    std::vector<OutputLayout> layout;
    for (const auto& m : State::monitorState()->monitors())
        layout.push_back({m, m->m_mirrorOf, m->logicalBox(), m->logicalBoxMinusReserved(),
                          m->m_pixelSize, m->m_scale, m->m_transform, m->m_dpmsStatus});
    return layout;
}

Clock::duration framePeriod(double hz) {
    const auto period = std::chrono::duration<double>(1.0 / (std::isfinite(hz) && hz >= 1 ? hz : 60));
    return std::chrono::round<Clock::duration>(period);
}

Clock::time_point captureDeadline(Clock::duration interval) {
    // A standalone capture already gives the hidden client frame callbacks.
    // Allow two missed output slots. Service fences and independent popups
    // at least at the normal lease cadence even under continuous capture.
    if (interaction->lastCapture == Clock::time_point{})
        return {};
    return std::min(interaction->lastCapture + 3 * interval, interaction->lastSynthetic + FRAME_TIME);
}

bool sourceCapturePending(const PHLWINDOW& window, const PHLMONITOR& source) {
#if STASH_HYPRLAND_057
    return Screenshare::mgr()->outputCopyFBState(source).pendingWindowFrames > 0;
#else
    // Older Hyprland only reports pending monitor/region copies. A pending
    // callback belongs to this exact verified hidden source.
    const auto surface = window->wlSurface() ? window->wlSurface()->resource() : nullptr;
    return surface && (!surface->m_current.callbacks.empty() || !surface->m_current.presentationFeedbacks.empty());
#endif
}

void presentInteraction(const PHLMONITOR& output, Clock::duration interval) {
    const auto window = interaction->identity.window.lock();
    if (!window || !output)
        return;
    const auto source = window->m_monitor.lock();
    const auto now = Clock::now();
    if (source == output && (interaction->fps == FrameRate::Monitor || interaction->fps == FrameRate::Uncapped)
        && now < captureDeadline(interval))
        return;
    interaction->lastSynthetic = now;
    if (source && source != output && source->m_dpmsStatus && State::monitorState()->contains(source)
        && sourceCapturePending(window, source)) {
        // Hyprland copies window buffers on the source output's commit, even
        // when all the visible preview damage belongs to another display.
        source->scheduleFrame(Aquamarine::IOutput::AQ_SCHEDULE_NEEDS_FRAME);
    }
    presentWindow(window, output);
}

void scheduleInteractionFrames() {
    if (!interactionTimer)
        return;
    const auto monitor = interaction ? interaction->monitor.lock() : nullptr;
    if (!monitor || interaction->fps == FrameRate::Uncapped) {
        if (interactionTimer->armed())
            interactionTimer->updateTimeout(std::nullopt);
        interactionInterval = {};
        if (monitor && !interaction->outputFrame) {
            interaction->outputFrame = Event::bus()->m_events.render.preChecks.listen([](PHLMONITOR output) {
                if (interaction && interaction->fps == FrameRate::Uncapped && interaction->monitor.lock() == output && validateInteraction()) {
                    interaction->lastOutputFrame = Clock::now();
                    presentInteraction(output, framePeriod(output->m_refreshRate));
                }
            });
            monitor->scheduleFrame();
        }
        return;
    }
    interaction->outputFrame.reset();
    const double hz = interaction->fps == FrameRate::Monitor ? monitor->m_refreshRate : static_cast<int>(interaction->fps);
    const auto interval = framePeriod(hz);
    if (!interactionTimer->armed() || interval != interactionInterval) {
        const auto now = Clock::now();
        if (interval != interactionInterval || interactionDeadline + interval <= now)
            interactionDeadline = now;
        interactionInterval = interval;
        interactionDeadline += interval;
        if (interaction->fps == FrameRate::Monitor)
            interactionDeadline = std::max(interactionDeadline, captureDeadline(interval));
        interactionTimer->updateTimeout(interactionDeadline - now);
    }
}

// An idle view can stop copying pixels, but the client must still receive
// frame callbacks. Watch the surface tree for the first new frame instead
// of polling pixels, sampling screenshots, or relying on pointer activity.
struct AdaptiveView {
    struct Source {
        WP<CWLSurfaceResource> surface;
        CHyprSignalListener commit;
    };
    std::string id;
    std::unordered_map<CWLSurfaceResource*, Source> sources;
    static constexpr unsigned IDLE_TICKS = 12; // 800 ms at the passive lease cadence.
    unsigned quiet = 0;

    void wake() {
        if (quiet == IDLE_TICKS)
            postPreviewEvent("window-stash-preview-live", id);
        quiet = 0;
    }

    void sample(const PHLWINDOW& window) {
        if (!window->wlSurface() || !window->wlSurface()->resource())
            return;
        if (std::erase_if(sources, [](const auto& entry) { return entry.second.surface.expired(); }))
            wake();
        window->wlSurface()->resource()->breadthfirst([this](SP<CWLSurfaceResource> surface, const Vector2D&, void*) {
            if (sources.contains(surface.get()))
                return;
            wake();
            auto& source = sources[surface.get()];
            source.surface = surface;
            source.commit = surface->m_events.commit.listen([this] { wake(); });
        }, nullptr);
        if (quiet < IDLE_TICKS && ++quiet == IDLE_TICKS)
            postPreviewEvent("window-stash-preview-idle", id);
    }
};

std::unordered_map<CWindow*, AdaptiveView> adaptiveViews;

void synchronize() {
    synchronizeDrag();
    if (alwaysHover && !dragTargetOwners.contains(alwaysHover->owner))
        releaseAlwaysHover();
    clearPendingDesktopFullscreen();
    synchronizeConstrainedFullscreen();
    auto previous = std::move(active);
    active.clear();
    const auto now = Clock::now();
    for (auto it = owners.begin(); it != owners.end();) {
        if (it->second.expires <= now) {
            it = owners.erase(it);
            continue;
        }
        for (const auto& identity : it->second.windows) {
            const auto window = identity.window.lock();
            if (window && sameWindow(identity, window.get(), true))
                active.emplace(window.get(), identity);
        }
        ++it;
    }
    // A hidden client must be allowed to process the configure acknowledging
    // fullscreen cleanup before native hooks can be removed. This is scoped to
    // verified sources and ends at ACK, independently of capture/input leases.
    for (const auto& [id, transition] : fullscreenTransitions) {
        const auto window = transition.identity.window.lock();
        if (transition.waitingAck && window && sameWindow(transition.identity, window.get(), true))
            active.emplace(window.get(), transition.identity);
    }
    for (const auto& ended : endedInteractions) {
        const auto window = ended.source.window.lock();
        if (pendingDesktopFullscreen(ended) && window && sameWindow(ended.source, window.get(), true))
            active.emplace(window.get(), ended.source);
    }
    if (validateInteraction()) {
        const auto window = interaction->identity.window.lock();
        active.emplace(window.get(), interaction->identity);
    }
    if (alwaysHover && !g_pSessionLockManager->isSessionLocked() && !hasExclusiveKeyboardLayer()
        && validDragIdentity(alwaysHover->identity)) {
        const auto window = alwaysHover->identity.window.lock();
        active.emplace(window.get(), alwaysHover->identity);
    }
    if (dragDestination && validDragIdentity(dragDestination->identity)) {
        const auto window = dragDestination->identity.window.lock();
        active.emplace(window.get(), dragDestination->identity);
    }
    if (dragFeedback && validDragIdentity(dragFeedback->identity)) {
        const auto window = dragFeedback->identity.window.lock();
        active.emplace(window.get(), dragFeedback->identity);
    }
    std::erase_if(adaptiveViews, [](auto& entry) {
        const auto current = active.find(entry.first);
        if (current != active.end() && current->second.adaptive && current->second.id == entry.second.id)
            return false;
        entry.second.wake();
        return true;
    });
    for (const auto& [window, identity] : previous)
        if (!active.contains(window))
            naturalSuspension(identity);
    for (const auto& [window, identity] : active)
        window->setSuspended(false);
    scheduleInteractionFrames();
    if (frameTimer) {
        const bool pendingDesktop = std::any_of(endedInteractions.begin(), endedInteractions.end(), pendingDesktopFullscreen);
        const auto desired = active.empty() && (!fullscreenWindows.empty() || !fullscreenTransitions.empty()) ? std::chrono::milliseconds(500) : FRAME_TIME;
        if (owners.empty() && !interaction && fullscreenWindows.empty() && fullscreenTransitions.empty() && !pendingDesktop
            && dragTargetOwners.empty() && !dragSource && !dragDestination && !dragFeedback) {
            if (frameTimer->armed())
                frameTimer->updateTimeout(std::nullopt);
        } else if (!frameTimer->armed() || desired != frameInterval)
            frameTimer->updateTimeout(desired);
        frameInterval = desired;
    }
}

void recheckPointer() {
    // Hyprland caches the last motion that passed its cancellation hook. A
    // return to that exact pixel during a routed drag can be skipped before
    // our listener runs. Recheck only when the physical pointer actually moved.
    if (routedPointer && (interaction || alwaysHover) && !reloadPending && !g_pSessionLockManager->isSessionLocked()
        && !protocolDragActive() && !superClickGesture && *routedPointer != g_pInputManager->getMouseCoordsInternal().floor()) {
        routedPointer.reset();
        g_pInputManager->simulateMouseMovement();
    }
}

void interactionFrame() {
    recheckPointer();
    if (!validateInteraction())
        return;
    if (interaction->fps != FrameRate::Uncapped)
        presentInteraction(interaction->monitor.lock(), interactionInterval);
    scheduleInteractionFrames();
}

void frame() {
    recheckPointer();
    synchronize();
    // Protocol callbacks may synchronously release or replace leases.
    std::vector<PHLWINDOW> snapshot;
    snapshot.reserve(active.size());
    for (const auto& [raw, identity] : active)
        if (const auto window = identity.window.lock()) {
            if (identity.adaptive) {
                auto& view = adaptiveViews[raw];
                view.id = identity.id;
                view.sample(window);
            }
            snapshot.emplace_back(window);
        }
    for (const auto& window : snapshot) {
        if (interaction && interaction->identity.window == window) {
            // A quiescent output may have stopped rendering before the hidden
            // client requested its next callback. Wake it on the lease timer.
            if (interaction->fps == FrameRate::Uncapped && Clock::now() - interaction->lastOutputFrame >= FRAME_TIME) {
                if (const auto monitor = interaction->monitor.lock())
                    monitor->scheduleFrame();
            }
            continue;
        }
        presentWindow(window, window->m_monitor.lock());
    }
}

void field(lua_State* state, const char* name, lua_Integer value) {
    lua_pushinteger(state, value);
    lua_setfield(state, -2, name);
}
void field(lua_State* state, const char* name, const std::string& value) {
    lua_pushlstring(state, value.data(), value.size());
    lua_setfield(state, -2, name);
}
void booleanField(lua_State* state, const char* name, bool value) {
    lua_pushboolean(state, value);
    lua_setfield(state, -2, name);
}
void numberField(lua_State* state, const char* name, double value) {
    lua_pushnumber(state, value);
    lua_setfield(state, -2, name);
}
double readNumber(lua_State* state, int table, const char* name) {
    lua_getfield(state, table, name);
    if (lua_type(state, -1) != LUA_TNUMBER)
        throw std::invalid_argument("Expected a numeric rectangle field");
    const auto value = lua_tonumber(state, -1);
    lua_pop(state, 1);
    if (!std::isfinite(value) || std::abs(value) > 1000000)
        throw std::invalid_argument("Invalid rectangle field");
    return value;
}
CBox readRect(lua_State* state, int table) {
    const int index = lua_absindex(state, table);
    if (lua_type(state, index) != LUA_TTABLE)
        throw std::invalid_argument("Expected a rectangle table");
    CBox rect{readNumber(state, index, "x"), readNumber(state, index, "y"),
              readNumber(state, index, "width"), readNumber(state, index, "height")};
    if (rect.w <= 0 || rect.h <= 0 || rect.w > 32768 || rect.h > 32768)
        throw std::invalid_argument("Invalid rectangle dimensions");
    return rect;
}
Identity lookupIdentity(lua_State* state, int table) {
    const int index = lua_absindex(state, table);
    if (lua_type(state, index) != LUA_TTABLE)
        throw std::invalid_argument("Expected a window identity table");
    Identity identity;
    identity.id = stringField(state, index, "id");
    identity.tag = stringField(state, index, "tag");
    identity.address = integerHex(stringField(state, index, "address"));
    identity.stable = integerHex(stringField(state, index, "stable_id"));
    if (!hexadecimal(identity.id, 32) || identity.tag != "window-stash-" + identity.id)
        throw std::invalid_argument("Invalid stash ownership identity");
    lua_getfield(state, index, "pid");
    if (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 1
        || lua_tointeger(state, -1) > std::numeric_limits<pid_t>::max())
        throw std::invalid_argument("Invalid window PID");
    identity.pid = lua_tointeger(state, -1);
    lua_pop(state, 1);
    for (const auto& window : Desktop::windowState()->windows()) {
        if (sameWindow(identity, window.get(), true)) {
            identity.window = window;
            break;
        }
    }
    return identity;
}

Identity readIdentity(lua_State* state, int table) {
    auto identity = lookupIdentity(state, table);
    if (!identity.window)
        throw std::invalid_argument("The interaction window is no longer owned and stashed");
    return identity;
}

SourceGeometry sourceGeometryDetails(const Identity& identity, bool snapResize) {
    SourceGeometry result;
    const auto window = identity.window.lock();
    if (!window || !sameWindow(identity, window.get(), true)) {
        result.reason = "window-unavailable";
        return result;
    }
    result.xwayland = BridgeView::x11(window);
    if (reloadPending)
        result.reason = "support-reloading";
    else if (window->m_ruleApplicator->noScreenShare().valueOrDefault())
        result.reason = "capture-unavailable";
    else if (!BridgeView::floating(window))
        result.reason = "source-not-floating";
    else if (Fullscreen::controller()->getFullscreenModes(window).internal != Fullscreen::FSMODE_NONE)
        result.reason = "source-fullscreen";
    else if (std::any_of(fullscreenTransitions.begin(), fullscreenTransitions.end(), [&](const auto& item) {
        return item.second.resize != FullscreenResize::None && sameWindow(item.second.identity, window.get(), true);
    }))
        result.reason = "fullscreen-cleanup";
    if (!result.reason.empty())
        return result;

    // Finish only the parked window's animation. The app must still commit
    // the new dimensions before input resumes.
    if (snapResize && !interaction && !endingInteraction)
        window->sizeAnimation()->warp();

    const auto root = window->wlSurface() ? window->wlSurface()->resource() : nullptr;
    if (!root || !root->m_mapped || !root->m_current.texture) {
        result.reason = "surface-unavailable";
        return result;
    }
    const auto validSize = [](const Vector2D& size) {
        return std::isfinite(size.x) && std::isfinite(size.y)
            && size.x >= 1 && size.y >= 1 && size.x <= 32768 && size.y <= 32768;
    };
    const auto matches = [](const Vector2D& first, const Vector2D& second) {
        return std::abs(first.x - second.x) < 0.01 && std::abs(first.y - second.y) < 0.01;
    };
    const auto goal = window->size(Desktop::View::IGeometric::GEOMETRIC_GOAL);
    result.surface = root->m_current.size;
    result.configured = BridgeView::reportedSize(window);
    if (result.xwayland) {
        // XWayland has no XDG configure acknowledgements. Its committed buffer
        // geometry must independently agree with the requested logical size;
        // m_reportedSize alone is updated even by an old-size surface commit.
        const auto scale = BridgeView::x11Scale(window);
        if (!std::isfinite(scale) || scale <= 0) {
            result.reason = "invalid-source-scale";
            return result;
        }
        result.surface /= scale;
        result.configured /= scale;
        result.size = result.surface;
    } else if (BridgeView::xdgSurface(window)) {
        // onAck updates pending surface state. getReportedSize() reads the
        // acknowledged size only after that state has passed commit/fence
        // processing, alongside XDG's committed window geometry.
        const auto geometry = BridgeView::xdgSurface(window)->m_current.geometry;
        result.size = geometry.size() == Vector2D{} ? result.surface : geometry.size();
        if (validSize(result.size) && geometry.size() != Vector2D{}) {
            const auto bounds = root->extends();
            const auto position = geometry.pos(), extent = bounds.pos();
            const auto extentSize = bounds.size();
            if (position.x < extent.x - 0.01 || position.y < extent.y - 0.01
                || position.x + result.size.x > extent.x + extentSize.x + 0.01
                || position.y + result.size.y > extent.y + extentSize.y + 0.01) {
                result.reason = "frame-pending";
                return result;
            }
        }
    } else {
        result.reason = "unsupported-source";
        return result;
    }
    if (!validSize(goal) || !validSize(result.size) || !validSize(result.surface) || !validSize(result.configured))
        result.reason = "invalid-source-geometry";
    else if (!matches(result.configured, goal))
        result.reason = "configure-pending";
    else if (!matches(result.size, goal))
        result.reason = "frame-pending";
    else if (!matches(window->size(Desktop::View::IGeometric::GEOMETRIC_CURRENT), goal))
        result.reason = "animation-pending";
    else
        result.ready = true;
    return result;
}

int sourceGeometry(lua_State* state) {
    try {
        const auto identity = readIdentity(state, 1);
        const auto geometry = sourceGeometryDetails(identity, lua_isboolean(state, 2) && lua_toboolean(state, 2));
        lua_newtable(state);
        if (const auto window = identity.window.lock(); window && !geometry.xwayland) {
            if (const auto xdg = BridgeView::xdgSurface(window); xdg && xdg->m_toplevel) {
                const auto minimum = xdg->m_toplevel->m_current.minSize;
                numberField(state, "minWidth", std::clamp(minimum.x, 0.0, 8192.0));
                numberField(state, "minHeight", std::clamp(minimum.y, 0.0, 8192.0));
            }
        }
        booleanField(state, "ready", geometry.ready);
        booleanField(state, "xwayland", geometry.xwayland);
        numberField(state, "width", geometry.size.x);
        numberField(state, "height", geometry.size.y);
        numberField(state, "configuredWidth", geometry.configured.x);
        numberField(state, "configuredHeight", geometry.configured.y);
        numberField(state, "surfaceWidth", geometry.surface.x);
        numberField(state, "surfaceHeight", geometry.surface.y);
        field(state, "reason", geometry.reason);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

void interactionDetails(lua_State* state, const std::string& owner) {
    lua_newtable(state);
    const bool matches = interaction && (owner.empty() || interaction->owner == owner);
    booleanField(state, "active", matches);
    booleanField(state, "keyboard", matches && interaction->keyboard);
    booleanField(state, "keyboardFocused", matches && interaction->keyboardFocused);
    booleanField(state, "restoreRequested", false);
    booleanField(state, "desktopFullscreenPending", false);
    field(state, "fullscreen", matches ? interaction->constrainFullscreen ? "preview" : "desktop" : "");
    booleanField(state, "previewFullscreen", matches && fullscreenWindows.contains(interaction->identity.id)
                 && fullscreenWindows.at(interaction->identity.id).client == Fullscreen::FSMODE_FULLSCREEN);
    field(state, "activationOrigin", matches ? interaction->activationOrigin : "");
    field(state, "pointerActivationAllowance", matches ? interaction->pointerActivationAllowance : 0);
    field(state, "pointerActivationRemainingMs", matches ? std::max<int64_t>(0,
          std::chrono::duration_cast<std::chrono::milliseconds>(interaction->pointerActivationDeadline - Clock::now()).count()) : 0);
    field(state, "clientActivationEvents", matches ? interaction->clientActivationEvents : 0);
    field(state, "keyboardActivationAcknowledgements", matches ? interaction->keyboardActivationAcknowledgements : 0);
    field(state, "pointerActivationAcknowledgements", matches ? interaction->pointerActivationAcknowledgements : 0);
    field(state, "fullscreenActivationAcknowledgements", matches ? interaction->fullscreenActivationAcknowledgements : 0);
    field(state, "heldKeys", matches ? interaction->keys.size() : 0);
    field(state, "keyEvents", matches ? interaction->keyEvents : 0);
    if (matches) {
        field(state, "owner", interaction->owner);
        field(state, "id", interaction->identity.id);
        field(state, "reason", "active");
        if (interaction->fps == FrameRate::Monitor || interaction->fps == FrameRate::Uncapped)
            field(state, "fps", interaction->fps == FrameRate::Monitor ? "monitor" : "uncapped");
        else
            field(state, "fps", static_cast<int>(interaction->fps));
        field(state, "heldButtons", interaction->buttons.size());
        field(state, "motionEvents", interaction->motionEvents);
        field(state, "buttonEvents", interaction->buttonEvents);
        field(state, "axisEvents", interaction->axisEvents);
        numberField(state, "lastAxisDelta", interaction->lastAxisDelta);
        field(state, "lastAxisDiscrete", interaction->lastAxisDiscrete);
        field(state, "lastAxisSource", interaction->lastAxisSource);
        lua_newtable(state);
        numberField(state, "x", interaction->lastLocal.x);
        numberField(state, "y", interaction->lastLocal.y);
        lua_setfield(state, -2, "lastLocal");
        lua_newtable(state);
        numberField(state, "x", interaction->lastGlobal.x);
        numberField(state, "y", interaction->lastGlobal.y);
        lua_setfield(state, -2, "lastGlobal");
        lua_newtable(state);
        numberField(state, "x", interaction->rect.x);
        numberField(state, "y", interaction->rect.y);
        numberField(state, "width", interaction->rect.w);
        numberField(state, "height", interaction->rect.h);
        lua_setfield(state, -2, "rect");
    } else {
        field(state, "owner", owner);
        field(state, "id", "");
        field(state, "reason", "inactive");
        field(state, "heldButtons", 0);
        for (auto it = endedInteractions.rbegin(); it != endedInteractions.rend(); ++it) {
            if ((!owner.empty() && it->owner == owner) || (owner.empty() && it == endedInteractions.rbegin())) {
                field(state, "owner", it->owner);
                field(state, "id", it->id);
                field(state, "reason", it->reason);
                booleanField(state, "restoreRequested", it->restoreRequested && !it->handedOff);
                booleanField(state, "desktopFullscreenPending", pendingDesktopFullscreen(*it));
                field(state, "fullscreen", it->constrainFullscreen ? "preview" : "desktop");
                booleanField(state, "previewFullscreen", fullscreenWindows.contains(it->id)
                             && fullscreenWindows.at(it->id).client == Fullscreen::FSMODE_FULLSCREEN);
                field(state, "activationOrigin", it->activationOrigin);
                field(state, "pointerActivationAllowance", it->pointerActivationAllowance);
                field(state, "pointerActivationRemainingMs", it->pointerActivationRemainingMs);
                field(state, "clientActivationEvents", it->clientActivationEvents);
                field(state, "keyboardActivationAcknowledgements", it->keyboardActivationAcknowledgements);
                field(state, "pointerActivationAcknowledgements", it->pointerActivationAcknowledgements);
                field(state, "fullscreenActivationAcknowledgements", it->fullscreenActivationAcknowledgements);
                break;
            }
        }
    }
}

int interactionStatus(lua_State* state) {
    try {
        const auto owner = lua_isnoneornil(state, 1) ? std::string{} : stringAt(state, 1);
        if (!owner.empty() && !hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid interaction owner");
        synchronize();
        interactionDetails(state, owner);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int resizeCursor(lua_State* state) {
    try {
        if (lua_type(state, 1) != LUA_TTABLE)
            throw std::invalid_argument("Expected a preview resize cursor request");
        lua_getfield(state, 1, "serial");
        if (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 1
            || static_cast<uint64_t>(lua_tointeger(state, -1)) > std::numeric_limits<uint32_t>::max())
            throw std::invalid_argument("Invalid preview resize gesture serial");
        const auto serial = static_cast<uint32_t>(lua_tointeger(state, -1));
        lua_pop(state, 1);
        const auto corner = stringField(state, 1, "corner");
        lua_pushboolean(state, setResizeCursor(serial, corner));
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

void dragStatus(lua_State* state, const std::string& owner = "") {
    booleanField(state, "dragActive", protocolDragActive());
    const auto id = dragDestination ? dragDestination->identity.id : dragFeedback ? dragFeedback->identity.id : "";
    field(state, "targetId", id);
    field(state, "targetRevision", dragTargetRevision);
    field(state, "dropRevision", dragDropRevision);
    field(state, "dragOwners", dragTargetOwners.size());
    size_t targets = 0;
    for (const auto& [owner, lease] : dragTargetOwners)
        targets += lease.targets.size();
    field(state, "dragTargets", targets);
    field(state, "alwaysRevision", alwaysRevision);
    field(state, "activeId", interaction && !interaction->sceneOwner.empty()
        && (owner.empty() || interaction->sceneOwner == owner) ? interaction->identity.id : "");
    field(state, "keyboardMonitor", alwaysKeyboardMonitor(owner));
    field(state, "hoverId", alwaysHover && (owner.empty() || alwaysHover->owner == owner) ? alwaysHover->identity.id : "");
    const auto handoff = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& ended) {
        return (owner.empty() || ended.sceneOwner == owner) && pendingAlwaysHandoff(ended);
    });
    field(state, "handoffId", handoff != endedInteractions.end() ? handoff->id : "");
    field(state, "handoffOwner", handoff != endedInteractions.end() ? handoff->owner : "");
    field(state, "handoffMonitor", handoff != endedInteractions.end() ? handoff->monitor : "");
    field(state, "handoffReason", handoff != endedInteractions.end() ? handoff->reason : "");
    booleanField(state, "desktopFullscreenPending", handoff != endedInteractions.end() && pendingDesktopFullscreen(*handoff));
}

InputPolicy readInputPolicy(lua_State* state, int table) {
    table = lua_absindex(state, table);
    lua_getfield(state, table, "keyboard");
    if (!lua_isnil(state, -1) && lua_type(state, -1) != LUA_TBOOLEAN)
        throw std::invalid_argument("Expected a keyboard flag");
    const bool keyboard = lua_toboolean(state, -1);
    lua_pop(state, 1);
    if (keyboard && !keyboardSupported)
        throw std::invalid_argument("Keyboard interaction is unavailable: " + keyboardError);
    lua_getfield(state, table, "fullscreen");
    const auto fullscreen = lua_isnil(state, -1) ? std::string("preview") : stringAt(state, -1);
    lua_pop(state, 1);
    if (fullscreen != "preview" && fullscreen != "desktop")
        throw std::invalid_argument("Fullscreen policy must be preview or desktop");
    const bool constrainFullscreen = fullscreen == "preview";
    if (constrainFullscreen && !constrainedFullscreenSupported)
        throw std::invalid_argument("Constrained fullscreen is unavailable: " + fullscreenError);
    lua_getfield(state, table, "fps");
    FrameRate fps = FrameRate::Monitor;
    if (lua_isinteger(state, -1) && (lua_tointeger(state, -1) == 30 || lua_tointeger(state, -1) == 60))
        fps = static_cast<FrameRate>(lua_tointeger(state, -1));
    else if (!lua_isnil(state, -1)) {
        const auto value = lua_type(state, -1) == LUA_TSTRING ? stringAt(state, -1) : std::string{};
        if (value == "uncapped")
            fps = FrameRate::Uncapped;
        else if (value != "monitor")
            throw std::invalid_argument("Interaction FPS must be monitor, uncapped, 30 or 60");
    }
    lua_pop(state, 1);
    xkb_keysym_t exitSymbol = XKB_KEY_NoSymbol;
    uint32_t exitModifiers = 0;
    lua_getfield(state, table, "exitShortcut");
    if (!lua_isnil(state, -1)) {
        if (!keybindHook)
            throw std::invalid_argument("The native exit shortcut is unavailable: " + keyboardError);
        if (lua_type(state, -1) != LUA_TTABLE)
            throw std::invalid_argument("Expected an exit shortcut table");
        const auto key = stringField(state, -1, "key");
        exitSymbol = xkb_keysym_from_name(key.c_str(), XKB_KEYSYM_CASE_INSENSITIVE);
        if (exitSymbol == XKB_KEY_NoSymbol || (exitSymbol >= XKB_KEY_Shift_L && exitSymbol <= XKB_KEY_Hyper_R))
            throw std::invalid_argument("Invalid exit shortcut key");
        lua_getfield(state, -1, "modmask");
        if (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 0 || (lua_tointeger(state, -1) & ~77LL))
            throw std::invalid_argument("Invalid exit shortcut modifiers");
        exitModifiers = lua_tointeger(state, -1);
        lua_pop(state, 1);
    }
    lua_pop(state, 1);
    lua_getfield(state, table, "followPointer");
    if (!lua_isnil(state, -1) && lua_type(state, -1) != LUA_TBOOLEAN)
        throw std::invalid_argument("Expected a followPointer flag");
    const bool followPointer = keyboard && lua_toboolean(state, -1);
    lua_pop(state, 1);
    return {keyboard, constrainFullscreen, fps, exitSymbol, exitModifiers, followPointer};
}

int dragTargets(lua_State* state) {
    try {
        if (reloadPending || g_pSessionLockManager->isSessionLocked())
            throw std::invalid_argument("The preview drag-and-drop display is unavailable");
        if (lua_type(state, 1) != LUA_TTABLE)
            throw std::invalid_argument("Expected a drag target lease");
        const auto owner = stringField(state, 1, "owner");
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid drag target owner");
        DragTargetLease lease{};
        lease.expires = Clock::now() + LEASE_TIME;
        lua_getfield(state, 1, "raiseAck");
        lease.tracksStack = !lua_isnil(state, -1);
        if (lease.tracksStack && (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 0))
            throw std::invalid_argument("Invalid preview stacking acknowledgement");
        const auto raiseAck = static_cast<uint64_t>(lua_tointeger(state, -1));
        lua_pop(state, 1);
        lua_getfield(state, 1, "always");
        if (!lua_isnil(state, -1)) {
            if (lua_type(state, -1) != LUA_TTABLE || !handoffSupported)
                throw std::invalid_argument("Always-interactive preview input is unavailable");
            lease.always = readInputPolicy(state, -1);
        } else if (!dragDropSupported)
            throw std::invalid_argument("Native file drag-and-drop is unavailable: " + dragDropError);
        lua_pop(state, 1);
        synchronizeDrag();
        if (!dragTargetOwners.contains(owner) && dragTargetOwners.size() >= MAX_OWNERS)
            throw std::invalid_argument("Too many drag target owners");
        lua_getfield(state, 1, "targets");
        if (lua_type(state, -1) != LUA_TTABLE || lua_rawlen(state, -1) > 128)
            throw std::invalid_argument("Invalid drag targets");
        for (size_t i = 1; i <= lua_rawlen(state, -1); ++i) {
            lua_rawgeti(state, -1, i);
            const int item = lua_absindex(state, -1);
            if (lua_type(state, item) != LUA_TTABLE)
                throw std::invalid_argument("Expected a drag target table");
            DragTarget target;
            const auto name = stringField(state, item, "monitor");
            if (name.empty())
                throw std::invalid_argument("Expected a drag target monitor name");
            PHLMONITOR monitor;
            for (const auto& candidate : State::monitorState()->monitors())
                if (candidate->m_name == name)
                    monitor = candidate;
            target.monitor = monitor;
            const bool outputAvailable = monitor && monitor->m_dpmsStatus;
            const CBox output = outputAvailable ? CBox{monitor->m_position, monitor->m_size} : CBox{};
            auto checkOutput = [&](const CBox& box) {
                if (outputAvailable && (box.x < output.x || box.y < output.y || box.x + box.w > output.x + output.w
                    || box.y + box.h > output.y + output.h))
                    throw std::invalid_argument("Drag target geometry is outside its monitor");
            };
            auto rectangle = [&](const char* field) {
                lua_getfield(state, item, field);
                auto box = readRect(state, -1);
                lua_pop(state, 1);
                checkOutput(box);
                return box;
            };
            lua_getfield(state, item, "stackable");
            if (!lua_isnil(state, -1) && lua_type(state, -1) != LUA_TBOOLEAN)
                throw std::invalid_argument("Invalid preview stacking flag");
            target.stackable = lease.always && lease.tracksStack && lua_toboolean(state, -1);
            lua_pop(state, 1);
            target.bounds = rectangle("bounds");
            target.rect = rectangle("rect");
            lua_getfield(state, item, "order");
            if (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 0 || lua_tointeger(state, -1) > 1000000)
                throw std::invalid_argument("Invalid drag target stacking order");
            target.order = lua_tointeger(state, -1);
            lua_pop(state, 1);
            lua_getfield(state, item, "eligible");
            if (lua_type(state, -1) != LUA_TBOOLEAN)
                throw std::invalid_argument("Expected drag target eligibility");
            target.eligible = lua_toboolean(state, -1);
            lua_pop(state, 1);
            if (target.eligible) {
                lua_getfield(state, item, "window");
                target.identity = lookupIdentity(state, -1);
                lua_pop(state, 1);
                // A close or rule change may race the controller's snapshot.
                // Keep its footprint as an occluder and renew the other cards.
                target.eligible = validDragIdentity(*target.identity);
            }
            lua_getfield(state, item, "excludeRects");
            if (lua_type(state, -1) != LUA_TTABLE || lua_rawlen(state, -1) > 16)
                throw std::invalid_argument("Invalid drag target exclusions");
            for (size_t j = 1; j <= lua_rawlen(state, -1); ++j) {
                lua_rawgeti(state, -1, j);
                const auto box = readRect(state, -1);
                lua_pop(state, 1);
                checkOutput(box);
                target.excluded.push_back(box);
            }
            lua_pop(state, 2);
            if (outputAvailable)
                lease.targets.push_back(std::move(target));
        }
        lua_pop(state, 1);
        const auto accepted = lease.targets.size();
        const auto old = dragTargetOwners.find(owner);
        if (old != dragTargetOwners.end() && old->second.always != lease.always && interaction && interaction->sceneOwner == owner)
            endInteraction("settings");
        if (old != dragTargetOwners.end() && lease.tracksStack && lease.always)
            for (const auto& press : old->second.pendingRaises)
                if (press.revision > raiseAck && applyRaise(lease, press))
                    lease.pendingRaises.push_back(press);
        if (accepted)
            dragTargetOwners[owner] = std::move(lease);
        else
            dragTargetOwners.erase(owner);
        renewAlwaysInteraction(owner);
        if (pendingHoverEntry && pendingHoverEntry->owner == owner)
            retryPendingHover();
        if (alwaysHover && alwaysHover->owner == owner && (!interaction || interaction->buttons.empty()) && !protocolDragActive()) {
            std::string scene;
            const auto target = alwaysTarget(g_pInputManager->getMouseCoordsInternal(), scene);
            if (!target || target->identity->id != alwaysHover->identity.id || owner != scene)
                releaseAlwaysHover();
        }
        synchronize();
        lua_newtable(state);
        field(state, "accepted", accepted);
        dragStatus(state, owner);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int dragRelease(lua_State* state) {
    try {
        const auto owner = stringAt(state, 1);
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid drag target owner");
        dragTargetOwners.erase(owner);
        if (pendingHoverEntry && pendingHoverEntry->owner == owner)
            pendingHoverEntry.reset();
        if (yieldedHoverFocus && yieldedHoverFocus->owner == owner)
            yieldedHoverFocus.reset();
        renewAlwaysInteraction(owner);
        synchronize();
        lua_pushboolean(state, true);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int interactionUpdate(lua_State* state) {
    try {
        if (reloadPending)
            throw std::invalid_argument("Preview support is being reloaded");
        if (!interaction && !managementButtons.empty())
            throw std::invalid_argument("Release preview management buttons before interacting");
        if (lua_type(state, 1) != LUA_TTABLE)
            throw std::invalid_argument("Expected an interaction lease table");
        if (endingInteraction)
            throw std::invalid_argument("The previous interaction is still releasing its input");
        if (!handoffSupported)
            throw std::invalid_argument("This compositor does not expose the required private-window focus guard");
        const auto owner = stringField(state, 1, "owner");
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid interaction owner");
        synchronize();
        for (const auto& ended : endedInteractions) {
            if (ended.owner == owner) {
                interactionDetails(state, owner);
                return 1;
            }
        }
        if (interaction && interaction->owner != owner)
            throw std::invalid_argument("Another preview is already receiving input");
        const auto policy = readInputPolicy(state, 1);
        lua_getfield(state, 1, "window");
        auto identity = readIdentity(state, -1);
        lua_pop(state, 1);
        if (identity.window->m_ruleApplicator->noScreenShare().valueOrDefault())
            throw std::invalid_argument("This window disallows screen capture");
        if (sourceHasConstraint(identity))
            throw std::invalid_argument("Pointer-locked or pointer-confined windows cannot receive miniature input");
        if (policy.keyboard && identity.window->m_ruleApplicator->noFocus().valueOrDefault())
            throw std::invalid_argument("This window disallows keyboard focus");
        if (interaction && interaction->identity.id != identity.id)
            throw std::invalid_argument("Release the current window before switching interaction targets");
        if (interaction && interaction->keyboard != policy.keyboard)
            throw std::invalid_argument("Release the current interaction before changing keyboard mode");
        if (interaction && interaction->constrainFullscreen != policy.constrainFullscreen)
            throw std::invalid_argument("Release the current interaction before changing fullscreen policy");
        if (policy.constrainFullscreen && Fullscreen::controller()->getFullscreenModes(identity.window.lock()).internal != Fullscreen::FSMODE_NONE)
            throw std::invalid_argument("Restore this window before entering preview-constrained fullscreen");
        if (policy.constrainFullscreen && fullscreenWindows.size() >= MAX_WINDOWS && !fullscreenWindows.contains(identity.id))
            throw std::invalid_argument("Too many fullscreen previews; leave fullscreen in another preview before interacting");
        const auto name = stringField(state, 1, "monitor");
        PHLMONITOR monitor;
        for (const auto& candidate : State::monitorState()->monitors())
            if (candidate->m_name == name)
                monitor = candidate;
        if (!monitor || !monitor->m_dpmsStatus || g_pSessionLockManager->isSessionLocked())
            throw std::invalid_argument("The interaction display is unavailable");
        lua_getfield(state, 1, "rect");
        const auto rect = readRect(state, -1);
        lua_pop(state, 1);
        if (rect.intersection(CBox{monitor->m_position, monitor->m_size}).empty())
            throw std::invalid_argument("The interaction rectangle is outside its display");
        std::vector<CBox> excluded;
        lua_getfield(state, 1, "excludeRects");
        if (!lua_isnil(state, -1)) {
            if (lua_type(state, -1) != LUA_TTABLE || lua_rawlen(state, -1) > 16)
                throw std::invalid_argument("Invalid interaction exclusions");
            for (size_t i = 1; i <= lua_rawlen(state, -1); ++i) {
                lua_rawgeti(state, -1, i);
                excluded.push_back(readRect(state, -1));
                lua_pop(state, 1);
            }
        }
        lua_pop(state, 1);
        if (!interaction)
            startInteraction(identity, owner, policy);
        interaction->rect = rect;
        interaction->excludeRects = std::move(excluded);
        if (interaction->monitor != monitor)
            interaction->lastCapture = {};
        interaction->monitor = monitor;
        interaction->fps = policy.fps;
        interaction->exitSymbol = policy.exitSymbol;
        interaction->exitModifiers = policy.exitModifiers;
        interaction->expires = Clock::now() + LEASE_TIME;
        synchronize();
        interactionDetails(state, owner);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int interactionRelease(lua_State* state) {
    try {
        const auto owner = stringAt(state, 1);
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid interaction owner");
        if (interaction && interaction->owner == owner)
            endInteraction("released");
        else if (std::none_of(endedInteractions.begin(), endedInteractions.end(), [&](const auto& ended) { return ended.owner == owner; }))
            rememberEnd(owner, "", "released");
        synchronize();
        lua_pushboolean(state, true);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int clearFullscreen(lua_State* state) {
    try {
        const auto identity = readIdentity(state, 1);
        const auto pending = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& ended) {
            return pendingDesktopFullscreen(ended) && ended.id == identity.id
                && sameWindow(ended.source, identity.window.lock().get(), true);
        });
        const auto owner = lua_isnoneornil(state, 2) ? std::string{} : stringAt(state, 2);
        if (!owner.empty() && (pending == endedInteractions.end() || owner != pending->owner))
            throw std::invalid_argument("The Desktop fullscreen handoff owner changed or expired");
        if (pending != endedInteractions.end()) {
            if (!owner.empty()) {
                lua_pushboolean(state, false);
                return 1;
            }
            clearDesktopFullscreen(*pending); // A normal Restore cancels the deferred desktop request.
        }
        const auto found = fullscreenWindows.find(identity.id);
        if (found != fullscreenWindows.end() && (found->second.identity.address != identity.address
            || found->second.identity.pid != identity.pid || found->second.identity.stable != identity.stable
            || found->second.identity.tag != identity.tag))
            throw std::invalid_argument("The fullscreen preview identity changed");
        lua_pushboolean(state, clearConstrainedFullscreen(identity.id));
        synchronize();
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int fullscreenCleanupPending(lua_State* state) {
    try {
        const auto identity = readIdentity(state, 1);
        const auto found = fullscreenTransitions.find(identity.id);
        if (found != fullscreenTransitions.end() && (found->second.identity.address != identity.address
            || found->second.identity.pid != identity.pid || found->second.identity.stable != identity.stable
            || found->second.identity.tag != identity.tag))
            throw std::invalid_argument("The fullscreen preview identity changed");
        synchronize();
        const auto current = fullscreenTransitions.find(identity.id);
        lua_pushboolean(state, current != fullscreenTransitions.end() && current->second.resize != FullscreenResize::None);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int interactionHandoff(lua_State* state) {
    try {
        if (reloadPending)
            throw std::invalid_argument("Preview support is being reloaded");
        const auto owner = stringAt(state, 1);
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid interaction owner");
        auto ended = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& item) { return item.owner == owner; });
        if (ended == endedInteractions.end() || !ended->restoreRequested)
            throw std::invalid_argument("This interaction did not request a window handoff");
        const auto source = ended->source.window.lock();
        if (!source || !sameWindow(ended->source, source.get(), false))
            throw std::invalid_argument("The original handoff window is no longer available");
        const auto destination = source->m_workspace;
        if (!destination || BridgeView::special(destination) || !BridgeView::visible(destination))
            throw std::invalid_argument("Restore the original window before completing its handoff");
        const auto sourceIdentity = ended->source;
        const auto children = ended->children;
        size_t moved = 0;
        PHLWINDOW focused;
        for (const auto& identity : children) {
            const auto child = identity.window.lock();
            if (!child || !sameWindow(identity, child.get(), false))
                continue;
            if (stashTagged(child) || !descendantOf(child, source))
                continue;
            // A new transient can map provisionally on the visible invoking
            // workspace. Its exact parent still determines the final restore
            // destination. Pre-existing mapped windows are never captured here.
            if (child->m_workspace != destination) {
                Desktop::globalWindowController()->moveWindowToWorkspace(child, destination);
                ++moved;
            }
            if (child->m_workspace == destination)
                focused = child;
        }
        // Workspace moves emit callbacks; find the owner again rather than
        // retaining an iterator across a reentrant release or new session.
        ended = std::find_if(endedInteractions.begin(), endedInteractions.end(), [&](const auto& item) { return item.owner == owner; });
        std::optional<DesktopFullscreenRequest> desktopFullscreen;
        if (ended != endedInteractions.end() && !ended->handedOff) {
            if (ended->handoffDeadline > Clock::now())
                desktopFullscreen = std::move(ended->desktopFullscreen);
            ended->desktopFullscreen.reset();
            ended->handedOff = true;
        }
        if (desktopFullscreen && sameWindow(sourceIdentity, source.get(), false)
            && source->m_workspace && !BridgeView::special(source->m_workspace) && BridgeView::visible(source->m_workspace)
            && desktopFullscreen->client.value_or(desktopFullscreen->internal.value_or(Fullscreen::FSMODE_NONE)) != Fullscreen::FSMODE_NONE)
            Fullscreen::controller()->setFullscreenMode(source, desktopFullscreen->internal, desktopFullscreen->client, desktopFullscreen->layoutAware);
        if (focused)
            Desktop::focusState()->fullWindowFocus(focused, Desktop::FOCUS_REASON_OTHER);
        lua_newtable(state);
        field(state, "moved", moved);
        booleanField(state, "focused", focused != nullptr);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int status(lua_State* state) {
    synchronize();
    lua_newtable(state);
    field(state, "protocol", 1);
    field(state, "version", STASH_BRIDGE_VERSION);
    field(state, "fingerprint", STASH_BRIDGE_FINGERPRINT);
    field(state, "modulePath", modulePath);
    field(state, "hyprlandHash", GIT_COMMIT_HASH);
    dragStatus(state);
    field(state, "reloadProtocol", 1);
    booleanField(state, "reloadPending", reloadPending);
    field(state, "pendingButtons", releasedButtons.size() + managementButtons.size() + (superClickGesture ? 1 : 0));
    field(state, "pendingManagementButtons", managementButtons.size());
    field(state, "pendingSuperClick", superClickGesture ? 1 : 0);
    booleanField(state, "resizeCursorActive", resizeCursorSerial != 0);
    field(state, "resizeCursorSerial", resizeCursorSerial);
    field(state, "resizeCursorShape", resizeCursorShape);
    field(state, "pendingKeys", releasedKeys.size());
    // Keep filtering synthetic cleanup's later physical releases until they
    // arrive. Removing hooks earlier could leak a release to another window or
    // trigger an unrelated release-bound window-manager action.
    booleanField(state, "reloadReady", reloadPending && !interaction && !endingInteraction
                 && owners.empty() && active.empty() && !pointerReleasePending() && releasedKeys.empty()
                 && fullscreenTransitions.empty());
    field(state, "pendingFullscreen", fullscreenTransitions.size() + std::count_if(endedInteractions.begin(), endedInteractions.end(), pendingDesktopFullscreen));
    const auto pendingResizes = std::count_if(fullscreenTransitions.begin(), fullscreenTransitions.end(), [](const auto& item) {
        return item.second.resize != FullscreenResize::None;
    });
    field(state, "pendingFullscreenResizes", pendingResizes);
    lua_newtable(state);
    int cleanupOrdinal = 1;
    for (const auto& [id, value] : fullscreenTransitions) {
        if (value.resize == FullscreenResize::None)
            continue;
        lua_pushlstring(state, id.data(), id.size());
        lua_rawseti(state, -2, cleanupOrdinal++);
    }
    lua_setfield(state, -2, "fullscreenCleanups");
    field(state, "owners", owners.size());
    field(state, "windows", active.size());
    field(state, "leaseTimeout", LEASE_TIME.count());
    numberField(state, "frameInterval", std::chrono::duration<double, std::milli>(interaction ? interactionInterval : frameInterval).count());
    field(state, "frames", frames);
    field(state, "preventedSuspends", preventedSuspends);
    field(state, "popupFrames", popupFrames);
    field(state, "constrainedFullscreenWindows", fullscreenWindows.size());
    lua_newtable(state);
    int fullscreenOrdinal = 1;
    for (const auto& [id, value] : fullscreenWindows) {
        lua_newtable(state);
        field(state, "id", id);
        field(state, "client", value.client);
        field(state, "originalClient", value.originalClient);
        lua_rawseti(state, -2, fullscreenOrdinal++);
    }
    lua_setfield(state, -2, "fullscreenWindows");
    lua_newtable(state);
    int ordinal = 1;
    for (const auto& [window, identity] : active) {
        lua_pushlstring(state, identity.id.data(), identity.id.size());
        lua_rawseti(state, -2, ordinal++);
    }
    lua_setfield(state, -2, "windowIds");
    interactionDetails(state);
    lua_setfield(state, -2, "interaction");
    lua_newtable(state);
    booleanField(state, "pointer", handoffSupported);
    booleanField(state, "monitorFramePacing", true);
    booleanField(state, "keyboard", keyboardSupported);
    booleanField(state, "exitShortcut", keybindHook != nullptr);
    booleanField(state, "popups", popupsSupported);
    booleanField(state, "popupPlacement", popupPositionHook != nullptr);
    booleanField(state, "handoff", handoffSupported);
    booleanField(state, "constrainedFullscreen", constrainedFullscreenSupported);
    booleanField(state, "sourceGeometry", true);
    booleanField(state, "superClickActivation", true);
    booleanField(state, "superCornerResize", true);
    booleanField(state, "superRightResize", true);
    booleanField(state, "superScrollZoom", true);
    booleanField(state, "adaptiveRendering", true);
    booleanField(state, "resizeCursor", true);
    booleanField(state, "interactiveResize", true);
    booleanField(state, "dragDrop", dragDropSupported);
    booleanField(state, "alwaysInteractive", handoffSupported);
    booleanField(state, "previewStacking", handoffSupported);
    booleanField(state, "followPointerFocus", handoffSupported && keyboardSupported);
    field(state, "dragDropError", dragDropError);
    field(state, "fullscreenError", fullscreenError);
    field(state, "fullscreenProtocol", 1);
    field(state, "keyboardError", keyboardError);
    field(state, "interactionProtocol", 1);
    lua_setfield(state, -2, "capabilities");
    return 1;
}

int prepareReload(lua_State* state) {
    reloadPending = true;
    cancelPreviewDrag();
    dragTargetOwners.clear();
    cancelSuperClick();
    endInteraction("bridge-reload");
    clearAllConstrainedFullscreen();
    owners.clear();
    clearPendingDesktopFullscreen(true);
    for (auto& ended : endedInteractions) {
        ended.restoreRequested = false;
        ended.handedOff = true;
    }
    synchronize();
    return status(state);
}

int cancelReload(lua_State* state) {
    reloadPending = false;
    return status(state);
}

int update(lua_State* state) {
    try {
        if (reloadPending)
            throw std::invalid_argument("Preview support is being reloaded");
        if (lua_type(state, 1) != LUA_TTABLE)
            throw std::invalid_argument("Expected a preview lease table");
        const auto owner = stringField(state, 1, "owner");
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid preview owner");
        lua_pushliteral(state, "windows");
        lua_rawget(state, 1);
        if (lua_type(state, -1) != LUA_TTABLE || lua_rawlen(state, -1) > MAX_WINDOWS)
            throw std::invalid_argument("Invalid preview windows");
        const auto count = lua_rawlen(state, -1);
        std::vector<Identity> requested;
        requested.reserve(count);
        for (size_t i = 1; i <= count; ++i) {
            lua_rawgeti(state, -1, i);
            if (lua_type(state, -1) != LUA_TTABLE)
                throw std::invalid_argument("Expected a window identity table");
            const int table = lua_gettop(state);
            Identity identity;
            identity.id = stringField(state, table, "id");
            identity.tag = stringField(state, table, "tag");
            identity.address = integerHex(stringField(state, table, "address"));
            identity.stable = integerHex(stringField(state, table, "stable_id"));
            lua_pushliteral(state, "adaptive");
            lua_rawget(state, table);
            identity.adaptive = lua_isboolean(state, -1) && lua_toboolean(state, -1);
            lua_pop(state, 1);
            if (!hexadecimal(identity.id, 32) || identity.tag != "window-stash-" + identity.id)
                throw std::invalid_argument("Invalid stash ownership identity");
            lua_pushliteral(state, "pid");
            lua_rawget(state, table);
            if (!lua_isinteger(state, -1) || lua_tointeger(state, -1) < 1
                || lua_tointeger(state, -1) > std::numeric_limits<pid_t>::max())
                throw std::invalid_argument("Invalid window PID");
            identity.pid = lua_tointeger(state, -1);
            lua_pop(state, 2);
            requested.emplace_back(std::move(identity));
        }
        lua_pop(state, 1);
        synchronize();
        if (!owners.contains(owner) && owners.size() >= MAX_OWNERS)
            throw std::invalid_argument("Too many preview owners");
        Lease lease{Clock::now() + LEASE_TIME, {}};
        for (auto& identity : requested) {
            for (const auto& window : Desktop::windowState()->windows()) {
                if (sameWindow(identity, window.get(), true)) {
                    identity.window = window;
                    lease.windows.emplace_back(std::move(identity));
                    break;
                }
            }
        }
        const size_t accepted = lease.windows.size();
        if (accepted)
            owners[owner] = std::move(lease);
        else
            owners.erase(owner);
        synchronize();
        lua_newtable(state);
        field(state, "accepted", accepted);
        field(state, "requested", requested.size());
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

int release(lua_State* state) {
    try {
        const auto owner = stringAt(state, 1);
        if (!hexadecimal(owner, 32))
            throw std::invalid_argument("Invalid preview owner");
        owners.erase(owner);
        synchronize();
        lua_pushboolean(state, true);
        return 1;
    } catch (const std::exception& error) {
        lua_pushnil(state);
        lua_pushstring(state, error.what());
        return 2;
    }
}

CFunctionHook* optionalHook(const std::string& name, const std::string& demangledPrefix, const void* replacement) {
    const auto functions = HyprlandAPI::findFunctionsByName(handle, name);
    const SFunctionMatch* target = nullptr;
    for (const auto& function : functions) {
        if (function.demangled.starts_with(demangledPrefix)) {
            if (target)
                throw std::runtime_error("Ambiguous keyboard focus function: " + name);
            target = &function;
        }
    }
    if (!target)
        throw std::runtime_error("Missing keyboard focus function: " + name);
    auto* hook = HyprlandAPI::createFunctionHook(handle, target->address, replacement);
    if (!hook || !hook->hook())
        throw std::runtime_error("Could not install keyboard focus function: " + name);
    return hook;
}

// The render pass normally clips damage to the output, even when the
// standalone export framebuffer is larger than that output.
bool oversizedCapture(const PHLWINDOW& window, const PHLMONITOR& monitor, const Vector2D& buffer) {
    return monitor && (buffer.x > monitor->m_transformedSize.x || buffer.y > monitor->m_transformedSize.y)
        && privateWindow(window) && stashTagged(window);
}

#if STASH_HYPRLAND_057
void renderWindow(Render::IHyprRenderer* renderer, Render::CRenderContext& context, PHLWINDOW window, PHLMONITOR monitor,
                  const Render::SWindowRenderPresentation& presentation, const Time::steady_tp& time, bool decorate,
                  Render::eRenderPassMode mode, bool ignorePosition, bool standalone) {
    struct SnapshotScope {
        bool& flag;
        bool previous = flag;
        ~SnapshotScope() { flag = previous; }
    } scope{context.m_renderingSnapshot};
    // The pass runs after this hook returns. Hyprland resets this context
    // after each frame, so ordinary output rendering keeps its optimizations.
    if (standalone && oversizedCapture(window, monitor, context.m_data.fbSize))
        context.m_data.noSimplify = true;
    // Workspace-scene selection includes mapped, non-inert popups even when
    // their window is hidden. Scope that choice to the interactive capture.
    auto capture = presentation;
    if (standalone && popupsSupported && interaction && sameWindow(interaction->identity, window.get(), true)) {
        capture.workspaceScene = true;
        // Standalone rendering skips window blur, but popup shadows still
        // sample the monitor backdrop unless this pass is a snapshot.
        context.m_renderingSnapshot = true;
        if (interaction->monitor == monitor && !context.m_blockSurfaceFeedback)
            interaction->lastCapture = time;
    }
    using Original = decltype(&renderWindow);
    reinterpret_cast<Original>(renderWindowHook->m_original)(renderer, context, window, monitor, capture, time,
                                                              decorate, mode, ignorePosition, standalone);
}
#else
// 0.56 reuses render data across frames. Keep the opt-out on this pass alone.
struct FullCapturePass final : IPassElement {
    bool needsLiveBlur() override { return false; }
    bool needsPrecomputeBlur() override { return false; }
    bool disableSimplification() override { return true; }
    const char* passName() override { return "Window Stash capture"; }
    ePassElementType type() override { return EK_CUSTOM; }
};

bool popupVisible(const Desktop::View::CPopup* popup) {
    if (captureWindow && popupsSupported && leased(captureWindow) && BridgeView::mappedPopup(popup) && popup->getMonitor()
        && popup->getT1Owner() == captureWindow->wlSurface())
        return true;
    using Original = bool (*)(const Desktop::View::CPopup*);
    return reinterpret_cast<Original>(popupVisibleHook->m_original)(popup);
}

void renderWindow(Render::IHyprRenderer* renderer, PHLWINDOW window, PHLMONITOR monitor, const Time::steady_tp& time,
                  bool decorate, Render::eRenderPassMode mode, bool ignorePosition, bool standalone) {
    struct CaptureScope {
        CWindow* previous;
        ~CaptureScope() { captureWindow = previous; }
    } scope{captureWindow};
    if (standalone && oversizedCapture(window, monitor, renderer->m_renderData.fbSize))
        renderer->m_renderPass.add(makeUnique<FullCapturePass>());
    if (standalone && popupsSupported && interaction && sameWindow(interaction->identity, window.get(), true)) {
        captureWindow = window.get();
        if (interaction->monitor == monitor && !renderer->m_bBlockSurfaceFeedback)
            interaction->lastCapture = time;
    }
    using Original = void (*)(Render::IHyprRenderer*, PHLWINDOW, PHLMONITOR, const Time::steady_tp&, bool, Render::eRenderPassMode, bool, bool);
    reinterpret_cast<Original>(renderWindowHook->m_original)(renderer, window, monitor, time, decorate, mode, ignorePosition, standalone);
}

#endif

void setupDragDrop() {
    try {
        dragFocusHook = optionalHook("setPointerFocus", "CSeatManager::setPointerFocus(", reinterpret_cast<const void*>(&dragPointerFocus));
        dragEnterHook = optionalHook("sendEnter", "CWLDataDeviceResource::sendEnter(", reinterpret_cast<const void*>(&dragEnter));
        dragMotionHook = optionalHook("sendMotion", "CWlDataDevice::sendMotion(unsigned int, int, int)", reinterpret_cast<const void*>(&dragMotion));
        dragStartHook = optionalHook("initiateDrag", "CWLDataDeviceProtocol::initiateDrag(", reinterpret_cast<const void*>(&dragStart));
        dragFinishHook = optionalHook("dropDrag", "CWLDataDeviceProtocol::dropDrag()", reinterpret_cast<const void*>(&dragFinish));
        dragDropSupported = true;
    } catch (const std::exception& error) {
        dragDropError = error.what();
        for (auto** hook : {&dragFinishHook, &dragStartHook, &dragMotionHook, &dragEnterHook, &dragFocusHook}) {
            if (*hook)
                HyprlandAPI::removeFunctionHook(handle, *hook);
            *hook = nullptr;
        }
    }
}

void positionPreviewPopup(CXDGPopupResource* popup, const CBox& available, const Vector2D& topLevel) {
    using Original = decltype(&positionPreviewPopup);
    auto original = reinterpret_cast<Original>(popupPositionHook->m_original);
    if (interaction && !endingInteraction && !reloadPending) {
        const auto window = interaction->identity.window.lock();
        if (window && sameWindow(interaction->identity, window.get(), true)) {
            const auto root = BridgeView::xdgSurface(window);
            auto parent = popup->m_parent.lock();
            while (parent && parent != root && parent->m_popup)
                parent = parent->m_popup->m_parent.lock();
            if (root && parent == root) {
                // Hyprland applies this popup's xdg_positioner rules (including
                // submenu offsets) before sending its first configure. Input and
                // capture then use the same compositor-owned surface geometry.
                const auto size = window->size(Desktop::View::IGeometric::GEOMETRIC_CURRENT);
                if (size.x > 0 && size.y > 0)
                    return original(popup, CBox{topLevel, size}, topLevel);
            }
        }
    }
    original(popup, available, topLevel);
}

void setupPopups() {
    try {
#if !STASH_HYPRLAND_057
        popupVisibleHook = optionalHook("visible", "Desktop::View::CPopup::visible() const", reinterpret_cast<const void*>(&popupVisible));
#endif
        renderWindowHook = optionalHook("renderWindow", "Render::IHyprRenderer::renderWindow(", reinterpret_cast<const void*>(&renderWindow));
        popupsSupported = true;
    } catch (const std::exception&) {
        for (auto** hook : {&renderWindowHook, &popupVisibleHook}) {
            if (*hook)
                HyprlandAPI::removeFunctionHook(handle, *hook);
            *hook = nullptr;
        }
    }
    if (popupsSupported) {
        try {
            popupPositionHook = optionalHook("applyPositioning", "CXDGPopupResource::applyPositioning(", reinterpret_cast<const void*>(&positionPreviewPopup));
        } catch (const std::exception&) {
            // Existing visible popups and the full-window fallback remain usable.
        }
    }
}

void windowOpened(PHLWINDOW candidate) {
    if (!candidate || stashTagged(candidate))
        return;
    if (interaction && !endingInteraction) {
        const auto source = interaction->identity.window.lock();
        if (source && sameWindow(interaction->identity, source.get(), true) && descendantOf(candidate, source))
            requestRestore("modal-dialog", candidate);
    }
    for (auto& ended : endedInteractions)
        pendingRelative(ended, candidate);
}

void fullscreenChanged(PHLWINDOW candidate) {
    if (!interaction || endingInteraction || !candidate || !sameWindow(interaction->identity, candidate.get(), true))
        return;
    const auto modes = Fullscreen::controller()->getFullscreenModes(candidate);
    if (interaction->constrainFullscreen && constrainedFullscreenSupported && modes.internal == Fullscreen::FSMODE_NONE)
        return;
    if (modes.internal != Fullscreen::FSMODE_NONE || modes.client != Fullscreen::FSMODE_NONE)
        requestRestore("source-fullscreen");
}

void setupFullscreen() {
    try {
        const auto functions = HyprlandAPI::findFunctionsByName(handle, "setWindowFullscreenModeClient");
        const SFunctionMatch* target = nullptr;
        for (const auto& function : functions) {
            if (!function.demangled.starts_with("Fullscreen::CFullscreenController::setWindowFullscreenModeClient("))
                continue;
            if (target)
                throw std::runtime_error("Ambiguous client fullscreen function");
            target = &function;
        }
        if (!target)
            throw std::runtime_error("Missing client fullscreen function");
        clientFullscreenFunction = target->address;
        fullscreenModeHook = optionalHook("setFullscreenMode", "Fullscreen::CFullscreenController::setFullscreenMode(",
                                          reinterpret_cast<const void*>(&setFullscreenMode));
        fullscreenActionHook = optionalHook("fullscreenWindow", "Config::Actions::fullscreenWindow(Fullscreen::eFullscreenMode, bool,",
                                            reinterpret_cast<const void*>(&fullscreenWindow));
        moveWorkspaceHook = optionalHook("moveWindowToWorkspace", "Desktop::CGlobalWindowController::moveWindowToWorkspace(",
                                         reinterpret_cast<const void*>(&moveWindowToWorkspace));
        constrainedFullscreenSupported = true;
    } catch (const std::exception& error) {
        fullscreenError = error.what();
        for (auto** hook : {&moveWorkspaceHook, &fullscreenActionHook, &fullscreenModeHook}) {
            if (*hook)
                HyprlandAPI::removeFunctionHook(handle, *hook);
            *hook = nullptr;
        }
        clientFullscreenFunction = nullptr;
    }
}

void setupHandoff() {
    try {
        rawFocusHook = optionalHook("rawWindowFocus", "Desktop::CFocusState::rawWindowFocus(", reinterpret_cast<const void*>(&rawWindowFocus));
        dispatchFocusHook = optionalHook("focus", "Config::Actions::focus(", reinterpret_cast<const void*>(&dispatchFocus));
        windowActivateHook = optionalHook("activate", "Desktop::View::CWindow::activate(", reinterpret_cast<const void*>(&activateWindow));
        warpCursorHook = optionalHook("warpCursor", "Desktop::View::CWindow::warpCursor(", reinterpret_cast<const void*>(&warpCursor));
        constraintActivateHook = optionalHook("activate", "CPointerConstraint::activate(", reinterpret_cast<const void*>(&activateConstraint));
        handoffSupported = true;
    } catch (const std::exception&) {
        for (auto** hook : {&constraintActivateHook, &warpCursorHook, &windowActivateHook, &dispatchFocusHook, &rawFocusHook}) {
            if (*hook)
                HyprlandAPI::removeFunctionHook(handle, *hook);
            *hook = nullptr;
        }
    }
}

void setupKeyboard() {
    try {
        // The active-session exit chord is useful in mouse-only mode too.
#if STASH_HYPRLAND_057
        constexpr auto keybindFunction = "Keybinds::CKeybindManager::onKeyEvent(";
#else
        constexpr auto keybindFunction = "CKeybindManager::onKeyEvent(";
#endif
        keybindHook = optionalHook("onKeyEvent", keybindFunction, reinterpret_cast<const void*>(&keybindEvent));
    } catch (const std::exception& error) {
        keyboardError = error.what();
        return;
    }
    try {
        focusWindowHook = optionalHook("window", "Desktop::CFocusState::window()", reinterpret_cast<const void*>(&focusedWindow));
        focusSurfaceHook = optionalHook("surface", "Desktop::CFocusState::surface()", reinterpret_cast<const void*>(&focusedSurface));
        keyboardSendHook = optionalHook("sendKeyboardKey", "CSeatManager::sendKeyboardKey(", reinterpret_cast<const void*>(&keyboardSend));
        keyboardSupported = true;
    } catch (const std::exception& error) {
        keyboardError = error.what();
        for (auto** hook : {&keyboardSendHook, &focusSurfaceHook, &focusWindowHook}) {
            if (*hook)
                HyprlandAPI::removeFunctionHook(handle, *hook);
            *hook = nullptr;
        }
    }
}
}

APICALL EXPORT std::string PLUGIN_API_VERSION() {
    return HYPRLAND_API_VERSION;
}

APICALL EXPORT PLUGIN_DESCRIPTION_INFO PLUGIN_INIT(HANDLE plugin) {
    handle = plugin;
    Dl_info module{};
    if (!dladdr(reinterpret_cast<const void*>(&status), &module) || !module.dli_fname)
        throw std::runtime_error("Cannot identify the preview bridge module path");
    modulePath = module.dli_fname;
    // Match both the commit and dependency ABI before touching any compositor
    // objects or hooking functions. The bridge is always compiled locally.
    if (std::string(__hyprland_api_get_hash()) != __hyprland_api_get_client_hash()
        || HyprlandAPI::getHyprlandVersion(handle).hash != GIT_COMMIT_HASH)
        throw std::runtime_error("Window Stash preview bridge must be rebuilt for this Hyprland version");
    const auto functions = HyprlandAPI::findFunctionsByName(handle, "setSuspended");
    const SFunctionMatch* target = nullptr;
    for (const auto& function : functions)
        if (function.demangled == "Desktop::View::CWindow::setSuspended(bool)") {
            if (target)
                throw std::runtime_error("Ambiguous Hyprland suspend function");
            target = &function;
        }
    if (!target)
        throw std::runtime_error("This Hyprland version does not expose the required suspend function");
    suspendHook = HyprlandAPI::createFunctionHook(handle, target->address, reinterpret_cast<void*>(&suspend));
    if (!suspendHook || !suspendHook->hook())
        throw std::runtime_error("Could not install the scoped preview suspend hook");
    if (!HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "update", update)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "release", release)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "status", status)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "prepare_reload", prepareReload)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "cancel_reload", cancelReload)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "drag_targets", dragTargets)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "drag_release", dragRelease)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "resize_cursor", resizeCursor)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "interaction_update", interactionUpdate)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "interaction_release", interactionRelease)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "clear_fullscreen", clearFullscreen)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "source_geometry", sourceGeometry)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "fullscreen_cleanup_pending", fullscreenCleanupPending)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "interaction_status", interactionStatus)
        || !HyprlandAPI::addLuaFunction(handle, LUA_NAMESPACE, "interaction_handoff", interactionHandoff))
        throw std::runtime_error("Could not register the preview lease API");
    mouseMoveListener = Event::bus()->m_events.input.mouse.move.listen(mouseMove);
    mouseButtonListener = Event::bus()->m_events.input.mouse.button.listen(mouseButton);
    mouseAxisListener = Event::bus()->m_events.input.mouse.axis.listen(mouseAxis);
    setupKeyboard();
    setupPopups();
    setupHandoff();
    setupFullscreen();
    setupDragDrop();
    keyboardFocusListener = g_pSeatManager->m_events.keyboardFocusChange.listen(keyboardFocusChanged);
    superClickFocusListener = g_pSeatManager->m_events.pointerFocusChange.listen([] {
        if (superClickGesture && !superClickSurfaceValid(superClickGesture->surface.lock()))
            cancelSuperClick();
        else if (superClickGesture && g_pSeatManager->m_state.pointerFocus.lock() != superClickGesture->surface.lock())
            superClickGesture->clickCancelled = true;
    });
    keyboardEventListener = Event::bus()->m_events.input.keyboard.key.listen(keyboardEvent);
    windowOpenListener = Event::bus()->m_events.window.openEarly.listen(windowOpened);
    fullscreenListener = Event::bus()->m_events.window.fullscreen.listen(fullscreenChanged);
    lockListener = g_pSessionLockManager->m_events.lock.listen([] { cancelPreviewDrag(); dragTargetOwners.clear(); cancelSuperClick(); endInteraction("locked", false); });
    monitorListener = Event::bus()->m_events.monitor.layoutChanged.listen([layout = outputLayout()]() mutable {
        auto updated = outputLayout();
        if (updated != layout) {
            layout = std::move(updated);
            cancelPreviewDrag();
            dragTargetOwners.clear();
            cancelSuperClick();
            endInteraction("display-changed");
        }
        synchronize();
    });
    workspaceListener = Event::bus()->m_events.workspace.active.listen([](PHLWORKSPACE) { cancelPreviewDrag(); dragTargetOwners.clear(); cancelSuperClick(); endInteraction("workspace-changed"); });
    frameTimer = makeShared<CEventLoopTimer>(std::nullopt,
        [](SP<CEventLoopTimer>, void*) { frame(); }, nullptr);
    g_pEventLoopManager->addTimer(frameTimer);
    interactionTimer = makeShared<CEventLoopTimer>(std::nullopt,
        [](SP<CEventLoopTimer>, void*) { interactionFrame(); }, nullptr);
    g_pEventLoopManager->addTimer(interactionTimer);
    return {"window-stash-preview", "Scoped rendering for visible Window Stash live previews", "artu-ole", STASH_BRIDGE_VERSION};
}

APICALL EXPORT void PLUGIN_EXIT() {
    reloadPending = true;
    clearResizeCursor();
    cancelPreviewDrag();
    dragTargetOwners.clear();
    if (superClickGesture) {
        // Supported reload waits for release. If forcibly unloaded, cancel the
        // frontend token; InputManager never recorded this press, so it also
        // discards a later unmatched release without dispatching mouse binds.
        const auto gesture = *superClickGesture;
        superClickGesture.reset();
        emitSuperClick(gesture, "cancel", g_pInputManager->getMouseCoordsInternal());
    }
    endInteraction("unloaded");
    clearAllConstrainedFullscreen();
    std::vector<PHLWINDOW> resizing;
    for (const auto& [id, value] : fullscreenTransitions)
        if (const auto window = value.identity.window.lock(); window && value.resize != FullscreenResize::None)
            resizing.push_back(window);
    for (const auto& window : resizing)
        cancelFullscreenResize(window);
    fullscreenTransitions.clear();
    mouseMoveListener.reset();
    mouseButtonListener.reset();
    mouseAxisListener.reset();
    keyboardFocusListener.reset();
    superClickFocusListener.reset();
    keyboardEventListener.reset();
    windowOpenListener.reset();
    fullscreenListener.reset();
    lockListener.reset();
    monitorListener.reset();
    workspaceListener.reset();
    owners.clear();
    synchronize();
    if (frameTimer) {
        frameTimer->cancel();
        g_pEventLoopManager->removeTimer(frameTimer);
        frameTimer.reset();
    }
    if (interactionTimer) {
        interactionTimer->cancel();
        g_pEventLoopManager->removeTimer(interactionTimer);
        interactionTimer.reset();
    }
    // Hyprland removes the hook and Lua callbacks after this function returns.
}
