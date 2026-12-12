#pragma once

// Accessors shared by Hyprland 0.56 and 0.57. The compositor ABI itself is
// checked against the exact running build when the plugin is loaded.
namespace BridgeView {

#if STASH_HYPRLAND_057
inline auto mappedWindow(const auto& w) { return w->mapped(); }
inline auto pid(const auto& w) { return w->backend().pid(); }
inline auto stableId(const auto& w) { return w->metadata().stableID(); }
inline auto floating(const auto& w) { return w->isFloating(); }
inline auto x11(const auto& w) { return w->backend().isX11(); }
inline auto reportedSize(const auto& w) { return w->backend().reportedSize(); }
inline auto x11Scale(const auto& w) { return w->backend().surfaceScale(); }
inline auto popups(const auto& w) { return w->popupHead(); }
inline auto parent(const auto& w) { return w->backend().parent(); }
inline const auto& workspaceAddress(const auto& ws) { return ws->addressableName(); }
inline auto special(const auto& ws) { return ws->type() == Workspace::eWorkspaceType::SPECIAL; }
inline auto visible(const auto& ws) { return ws->visible(); }
inline auto mappedPopup(const auto& popup) { return popup->mapped(); }
inline auto activeLayer(const auto& layer) { return layer->mapped() && !(layer->m_flags & Desktop::View::LAYER_FLAG_DEAD) && layer->acceptsInput(); }
inline bool canRestoreFocus(const auto& view) {
    if (!view->mapped() || !view->acceptsInput())
        return false;
    if (const auto window = Desktop::View::CWindow::fromView(view))
        return window->m_workspace && window->m_workspace->visible();
    if (const auto layer = Desktop::View::CLayerSurface::fromView(view))
        return activeLayer(layer);
    return true;
}

inline SP<CXDGSurfaceResource> xdgSurface(const auto& w) {
    const auto surface = w->resource();
    const auto role = surface ? dynamicPointerCast<CXDGSurfaceRole>(surface->m_role) : nullptr;
    return role ? role->m_xdgSurface.lock() : nullptr;
}

#else
inline auto mappedWindow(const auto& w) { return w->m_isMapped; }
inline auto pid(const auto& w) { return w->getPID(); }
inline auto stableId(const auto& w) { return w->m_stableID; }
inline auto floating(const auto& w) { return w->m_isFloating; }
inline auto x11(const auto& w) { return w->m_isX11; }
inline auto reportedSize(const auto& w) { return w->getReportedSize(); }
inline auto x11Scale(const auto& w) { return w->m_X11SurfaceScaledBy; }
inline auto popups(const auto& w) { return w->m_popupHead; }
inline auto parent(const auto& w) { return w->parent(); }
inline const auto& workspaceAddress(const auto& ws) { return ws->m_name; }
inline auto special(const auto& ws) { return ws->m_isSpecialWorkspace; }
inline auto visible(const auto& ws) { return ws->isVisible(); }
inline auto mappedPopup(const auto& popup) { return popup->m_mapped; }
inline auto activeLayer(const auto& layer) { return layer->m_mapped && layer->aliveAndVisible(); }
inline auto canRestoreFocus(const auto& view) { return view->visible(); }
inline auto xdgSurface(const auto& w) { return w->m_xdgSurface; }
#endif

} // namespace BridgeView
