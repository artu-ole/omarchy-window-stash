pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import QtQuick.Controls as Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets as Widgets
import Quickshell.Wayland
import Quickshell.Hyprland
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model
import "Motion.js" as Motion
import "SettingsPages.js" as SettingsPages

PanelWindow {
  id: surface
  readonly property var popupColors: Commons.Color.popups
  readonly property var fonts: Style.font
  readonly property var metrics: Style.spacing
  required property var stash
  readonly property var monitor: stash.screenMonitor(screen.name)
  readonly property var liveMonitor:Hyprland.monitorFor(screen)
  // The native monitor object can retain an old workspace after hotplugging.
  // Prefer the controller's compositor snapshot once that output is known.
  readonly property var activeWorkspaceId:Model.workspaceKey(monitor && monitor.activeWorkspace ? monitor.activeWorkspace : liveMonitor && liveMonitor.activeWorkspace)
  onActiveWorkspaceIdChanged: { if (stash.previewInteractionRequest && stash.previewInteractionRequest.monitor===screen.name) stash.endPreviewInteraction("workspace-changed"); if (floatingDock) floatingDock.close(); if (floatingPreviews) floatingPreviews.closeExpansion(); if (windowPreview) windowPreview.dismiss(true); if (contextMenuOpen && stash.contextWorkspace!==activeWorkspaceId) stash.closeContext(); if (modelDelay) modelDelay.restart() }
  readonly property var config: stash.snapshot.settings
  readonly property string animations: config.animations || "full"
  readonly property string animationSpeed:config.animationSpeed || "normal"
  readonly property real iconIdleOpacity:(config.iconOpacity === undefined ? 100 : config.iconOpacity)/100
  readonly property real canvasWidth:screen ? screen.width : width
  readonly property real canvasHeight:screen ? screen.height : height
  property var windows: []
  readonly property string groupingMode: config.grouping || "window"
  readonly property var groups: Model.groups(windows, groupingMode)
  property bool dialogOpen: false
  property string renderDialogKind:""
  property var renderDialogWindows:[]
  property string renderDialogQuery:""
  property int dialogFrames:0
  property int createdShelfIcons:0
  property int exitSerial:0
  property var completedExits:[]
  property string settingsSection:"general"
  property string settingsHelpKey:""
  onSettingsHelpKeyChanged:if (settingsHelpKey) Qt.callLater(revealSettingHelp)
  function revealSettingHelp() {
    if (!settingsHelpKey || !dialogOpen || renderDialogKind!=="settings") return
    var rows=settingItems().concat(numberItems(),opacityItems(),shortcutItems())
    var row=rows.find(function(item) {
      return item && item.visible && (item.modelData ? item.modelData.key : item.settingKey)===surface.settingsHelpKey
    })
    if (!row) return
    var top=row.mapToItem(settingsBody,0,0).y
    var bottom=row.helpDescription.mapToItem(settingsBody,0,row.helpDescription.height).y
    var inset=surface.metrics.sm
    var availableBottom=settingsViewport.contentY+settingsViewport.height
    if (bottom+inset>availableBottom || top<settingsViewport.contentY) {
      settingsViewport.cancelFlick()
      settingsViewport.contentY=Math.max(0,Math.min(top-inset,bottom+inset-settingsViewport.height,
        settingsViewport.contentHeight-settingsViewport.height))
    }
  }
  readonly property var settingsSections:[
    {value:"general",label:"General"}, {value:"layout",label:"Layout"},
    {value:"appearance",label:"Appearance"}, {value:"previews",label:"Previews"},
    {value:"interaction",label:"Interaction"}, {value:"shortcuts",label:"Shortcuts"}
  ].filter(function(section) {return section.value!=="interaction" || surface.previewMode})
  function selectSettingsSection(key) {
    if (settingsSection===key) return
    settingsSection=key
    settingsHelpKey=""
    if (settingsViewport) {
      settingsViewport.cancelFlick()
      settingsViewport.contentY=0
    }
  }
  onSettingsSectionsChanged:if (!previewMode && settingsSection==="interaction") selectSettingsSection("previews")
  property real settingsFormContentY:0
  property bool settingsScrollRestoring:false
  function recordExit(view,key,frames) {
    exitSerial++
    completedExits=completedExits.concat([{serial:exitSerial,view:view,key:key,frames:frames}]).slice(-16)
  }
  property real dialogReveal:dialogOpen ? 1 : 0
  Behavior on dialogReveal { NumberAnimation { id:dialogAnimation; duration:Motion.duration(surface.animations,surface.dialogOpen ? 180 : 140,100,surface.animationSpeed); easing.type:Easing.OutCubic } }
  onDialogRevealChanged: {
    if (dialogReveal>0 && dialogReveal<1) dialogFrames++
    if (dialogReveal===0 && !dialogOpen) renderDialogKind=""
  }
  readonly property string dockSide: config.dockSide || "bottom"
  readonly property bool dockFrameVisible: config.dockFrame === "shown"
  readonly property bool verticalDock: dockSide === "left" || dockSide === "right"
  readonly property bool staticDockLocked:config.staticDockLock!=="unlocked"
  readonly property var usableArea: Model.usableArea(canvasWidth, canvasHeight, monitor ? monitor.reserved : [])
  readonly property real requestedStaticIconSize:Model.iconSize(config.sizePreset,false,usableArea)
  readonly property real requestedFloatingIconSize:Model.iconSize(config.sizePreset,true,usableArea)
  property real staticIconSize:44
  property real floatingIconSize:48
  readonly property real staticScale:staticIconSize/44
  readonly property real floatingScale:floatingIconSize/48
  readonly property real dockGap:Math.max(1,metrics.sm*staticScale)
  readonly property real dockInset:metrics.xxs*staticScale
  property bool sizeResizing:false
  property bool sizingReady:false
  function updateSizes() {
    sizeResizing=true
    shelfWidthAnimation.complete(); shelfHeightAnimation.complete()
    staticIconSize=requestedStaticIconSize; floatingIconSize=requestedFloatingIconSize
    Qt.callLater(function() { surface.sizeResizing=false; surface.refreshInputMask() })
  }
  onRequestedStaticIconSizeChanged:if(sizingReady) updateSizes()
  onRequestedFloatingIconSizeChanged:if(sizingReady) updateSizes()
  readonly property bool bubbleMode: config.presentation === "bubbles"
  readonly property bool floatingMode: (config.presentation || "floating") === "floating"
  readonly property bool previewMode: config.presentation === "previews"
  property bool previewOutput:true
  readonly property bool previewHeld:floatingPreviews.held
  onPreviewHeldChanged:if(!previewHeld) Qt.callLater(stash.updatePreviewOutput)
  readonly property var previewDropTargets:previewMode && !dialogOpen && !contextMenuOpen ? floatingPreviews.dropScene() : []
  readonly property bool floatingDockOpen:floatingDock.open
  readonly property bool floatingPreviewsExpanded:floatingPreviews.expanded
  readonly property bool previewOpen:windowPreview.opened
  readonly property bool previewPending:windowPreview.pending
  readonly property bool previewsEnabled:!previewMode && (config.hoverPreview || "off")!=="off"
  readonly property bool livePreviewsEnabled:previewMode
    ? config.floatingPreviewUpdate!=="still" : config.hoverPreview==="live"
  readonly property string previewLayoutKey:JSON.stringify([config.presentation,config.scope,config.grouping,config.dockSide,config.floatingDirection,config.sizePreset])
  onPreviewLayoutKeyChanged:if (windowPreview) windowPreview.dismiss(true)
  function dismissPreview() { windowPreview.dismiss(true) }
  function dismissFloatingPreviews() { floatingPreviews.closeExpansion() }
  function activatePreviewInteraction(id) {return floatingPreviews.activateInteraction(id)}
  function foldPreviewAt(globalX,globalY) {
    if(!previewMode || dialogOpen || contextMenuOpen) return null
    return floatingPreviews.foldAt(globalX,globalY)
  }
  function preparePreviewFold(key,origin) {floatingPreviews.prepareFold(key,origin)}
  function handlePreviewShortcut(serial,phase,globalX,globalY) {
    if(!previewMode || dialogOpen || contextMenuOpen) {
      floatingPreviews.cancelBodyShortcut();floatingPreviews.finishResizeShortcut();return false
    }
    return floatingPreviews.handleActivationShortcut(serial,phase,globalX,globalY)
  }
  function handlePreviewResizeShortcut(serial,phase,globalX,globalY) {
    if(!previewMode || dialogOpen || contextMenuOpen) {
      floatingPreviews.finishResizeShortcut();return false
    }
    return floatingPreviews.handleResizeShortcut(serial,phase,globalX,globalY)
  }
  function handlePreviewZoom(steps,x,y) {
    return previewMode && !dialogOpen && !contextMenuOpen && floatingPreviews.handleZoom(steps,x,y)
  }
  function contextPreview(group) {
    if(config.presentation!=="previews" || !group?.windows?.length) return null
    const card=floatingPreviews.cardForKey("preview:"+group.key)
    return card && card.visible && !card.retiring && card.displayRecord?.id===group.windows[0].id ? card : null
  }
  function setPreviewAspect(card,aspect) {floatingPreviews.resetShape(card,aspect)}
  readonly property bool contextMenuOpen:stash.contextOpen && stash.contextScreen===screen.name
  readonly property bool previewInteractionOwnsScreen:(!!stash.previewInteractionRequest && stash.previewInteractionRequest.monitor===screen.name) || (!!stash.previewInteractionPendingRequest && stash.previewInteractionPendingRequest.monitor===screen.name)
  readonly property bool keyboardOpen: dialogOpen || floatingDock.open || contextMenuOpen || (floatingPreviewsExpanded && config.floatingPreviewInteraction!=="always" && !previewInteractionOwnsScreen)
  property bool pointerFocusHeld:false
  readonly property bool retainingPointerFocus:pointerFocusHeld && stash.pointerButtonHeld
  readonly property bool publicWindowFocused:Model.publicFocusClient(Hyprland.activeToplevel ? Hyprland.activeToplevel.lastIpcObject : null,stash.snapshot.windows)
  function beginPointerFocusHold() { if (keyboardOpen) pointerFocusHeld=true }
  Connections {
    target:surface.stash
    function onPointerButtonHeldChanged() { if (!surface.stash.pointerButtonHeld) surface.pointerFocusHeld=false }
  }
  Item {
    Shortcut {
      sequence:"Esc"
      context:Qt.WindowShortcut
      enabled:surface.retainingPointerFocus && !surface.keyboardOpen
      onActivated:surface.stash.resetPointerHold()
    }
  }
  onContextMenuOpenChanged: {
    refreshInputMask()
    if (contextMenuOpen) floatingDock.close("menu")
    else Qt.callLater(function() {
      if (surface.contextMenuOpen || !surface.dialogOpen) return
      if (surface.stash.dialogKind==="picker") search.forceActiveFocus()
      else if (surface.stash.dialogKind!=="") dialog.forceActiveFocus()
    })
  }
  readonly property string monitorKey: monitor ? Model.monitorKey(monitor) : screen.name
  readonly property var savedPositions: stash.snapshot.positions[monitorKey] || ({})
  StashStaticDockPosition {
    id:staticPlacement
    dock:shelf; area:surface.usableArea; monitor:surface.monitor
    monitorKey:Model.staticDockMonitorKey(surface.monitor || ({name:surface.screen.name})); side:surface.dockSide
    savedPositions:surface.stash.snapshot.positions[staticPlacement.monitorKey] || ({})
    gap:Math.max(Style.gapsOut,surface.metrics.lg)
    longMargin:surface.metrics.popupPadding
    enabled:!surface.staticDockLocked && surface.config.presentation==="dock" && surface.groups.length>0
      && !surface.dialogOpen && !surface.contextMenuOpen
    layoutKey:JSON.stringify([surface.config.presentation,surface.dockSide,surface.monitorKey,
      surface.activeWorkspaceId,surface.config.scope,surface.config.grouping,surface.config.sizePreset,
      surface.usableArea,gap,longMargin,surface.groups.map(function(group) { return group.key })])
    onStarted:windowPreview.dismiss(true)
    onHeldChanged:surface.refreshInputMask()
    onCanceled: {
      for (var i=0;i<dockIcons.count;i++) {
        var icon=dockIcons.itemAt(i) as StashIcon
        if (icon) icon.cancelPointerInteraction()
      }
      if (shelfPointer.pressed) shelfPointer.canceledGesture=true
    }
    onCommitted:function(monitor,key,position) { surface.stash.recordPosition(monitor,key,position,0) }
  }
  readonly property bool snapFloating: config.floatingPlacement !== "free"
  readonly property alias dragWorld:motionWorld
  function bubbleForKey(key:string):StashIcon {
    for (var i=0;i<bubbles.count;i++) {
      var icon=bubbles.itemAt(i) as StashIcon
      if (icon && icon.group.key===key) return icon
    }
    return null
  }
  function updateBubbleGrab() {
    var anyHeld=false
    for (var i=0;i<bubbles.count;i++) {
      var icon=bubbles.itemAt(i) as StashIcon
      if (icon && icon.positionHeld && !icon.retiring) { anyHeld=true;break }
    }
    bubbleHeld=anyHeld
  }
  StashDragWorld {
    id:motionWorld
    area:surface.usableArea
    snapEdges:surface.snapFloating
    physicsEnabled:surface.config.dragMotion!=="direct"
    animations:surface.animations; animationSpeed:surface.animationSpeed
    onMoved:function(key,x,y) {
      var icon=surface.bubbleForKey(key)
      if (icon && !icon.retiring) { icon.x=x;icon.y=y }
    }
    onActivityChanged:function(key,held,moving) {
      var icon=surface.bubbleForKey(key)
      if (!icon) return
      icon.positionHeld=held;icon.positionAnimating=moving
      surface.updateBubbleGrab()
    }
    onSettled:function(key,x,y) {
      if (surface.bubbleForKey(key)) surface.finishBubbleMove(key,x,y)
    }
  }
  property var bubbleDrafts: ({})
  readonly property var bubbleTargets: Model.bubbleLayout(bubblesModel.activeKeys,
    savedPositions, bubbleDrafts, canvasWidth, canvasHeight, usableArea, snapFloating,false,floatingIconSize,Math.max(1,metrics.sm*floatingScale))
  StashCollection { id:shelfModel; sourceGroups:surface.config.presentation==="dock" ? surface.groups : []; animations:surface.animations; animationSpeed:surface.animationSpeed }
  StashCollection { id:bubblesModel; sourceGroups:surface.bubbleMode ? surface.groups : []; animations:surface.animations; animationSpeed:surface.animationSpeed }
  onSavedPositionsChanged: {
    var next=Object.assign({},bubbleDrafts)
    Object.keys(next).forEach(function(key) {
      if (JSON.stringify(next[key]) === JSON.stringify(savedPositions[key])) delete next[key]
    })
    if (JSON.stringify(next) !== JSON.stringify(bubbleDrafts)) bubbleDrafts=next
  }
  function finishBubbleMove(key, x, y) {
    if (bubblesModel.activeKeys.indexOf(key)<0) return
    var point=[Math.round(x),Math.round(y)],next=Object.assign({},bubbleDrafts)
    next[key]=point
    if (JSON.stringify(next)!==JSON.stringify(bubbleDrafts)) bubbleDrafts=next
    stash.recordPosition(monitor,key,point[0],point[1])
  }

  property bool bubbleHeld: false
  property int createdBubbles: 0
  property var bubbleRegions: []
  property bool focusPrimed: false
  // Explicitly invalidate the composed mask after animated geometry changes.
  // https://quickshell.org/docs/v0.3.0/types/Quickshell/Region/#sig.changed
  function refreshInputMask() { if (!inputUpdate.running) inputUpdate.start() }
  Timer {
    id:inputUpdate; interval:0
    onTriggered: {
      inputMask.changed()
      // Region changes queue a polish in Quickshell. A static scene may have
      // no paint scheduled to flush the updated Wayland input mask.
      var window=surface.contentItem.Window.window
      if (window) window.update()
    }
  }
  onWidthChanged: refreshInputMask()
  onHeightChanged: refreshInputMask()
  function itemRect(item) {
    var point = item.mapToItem(surface.contentItem, 0, 0)
    return {x:point.x, y:point.y, width:item.width, height:item.height}
  }
  // Model changes map/unmap layer surfaces. Apply them outside binding
  // evaluation so the compositor's synchronous geometry updates cannot
  // recursively re-evaluate the visibility model.
  Timer {
    id: modelDelay
    interval: 1
    onTriggered: {
      var nextWindows = Model.visibleWindows(surface.stash.snapshot.windows,
        surface.activeWorkspaceId, surface.config.scope)
      // Reserve-only refreshes must preserve delegates, active drags and hover.
      if (JSON.stringify(nextWindows) !== JSON.stringify(surface.windows)) surface.windows = nextWindows
      surface.dialogOpen = surface.stash.dialogKind !== "" && surface.stash.dialogScreen === surface.screen.name
      if (surface.dialogOpen) {
        surface.renderDialogKind=surface.stash.dialogKind
        surface.renderDialogWindows=surface.stash.dialogWindows.slice()
        surface.renderDialogQuery=surface.stash.dialogQuery
      }
    }
  }
  Connections {
    target: surface.stash
    function onSnapshotChanged() { modelDelay.restart() }
    function onDialogKindChanged() { modelDelay.restart() }
    function onDialogScreenChanged() { modelDelay.restart() }
    function onDialogWindowsChanged() { modelDelay.restart() }
    function onDialogQueryChanged() { modelDelay.restart() }
    function onPositionsReset() {
      staticPlacement.drafts={}
      floatingDock.pendingPosition=null;floatingDock.schedulePlacement(true)
      surface.bubbleDrafts={}
    }
    function onResetConfirmationChanged() {
      if (!surface.dialogOpen || surface.renderDialogKind!=="settings") return
      var previousY=surface.settingsFormContentY
      Qt.callLater(function() {
        if (!surface.dialogOpen || surface.renderDialogKind!=="settings") return
        surface.settingsScrollRestoring=true
        settingsViewport.contentY=surface.stash.resetConfirmation ? 0
          : Math.max(0,Math.min(previousY,settingsViewport.contentHeight-settingsViewport.height))
        surface.settingsScrollRestoring=false
        if (surface.stash.resetConfirmation) resetCancel.forceActiveFocus()
        else if (!surface.stash.resetBusy) (surface.stash.resetPositionsOnly ? positionRequest : resetRequest).forceActiveFocus()
        else dialog.forceActiveFocus()
        settingsFocusDelay.restart()
      })
    }
    function onLastErrorChanged() {
      if (surface.dialogOpen && surface.renderDialogKind==="settings" && surface.stash.lastError!=="")
        Qt.callLater(function() { surface.scrollSettingsItem(settingsErrorText) })
    }
  }
  function numberItems() {
    var rows=[radiusRow]
    for (var i=0;i<previewTimingRows.count;i++) {
      var row=previewTimingRows.itemAt(i)
      if (row) rows.push(row)
    }
    return rows
  }
  function opacityItems() { return [iconOpacityRow,dockOpacityRow] }
  function within(item,ancestor) {
    for (var current=item;current;current=current.parent) if (current===ancestor) return true
    return false
  }
  function settingsFocusedItem() {
    var window=surface.contentItem.Window.window
    return surface.dialogOpen && surface.renderDialogKind==="settings" && window ? window.activeFocusItem : null
  }
  function settingsFocusTarget(item) {
    if (!item) return null
    var choices=settingItems(),numbers=numberItems(),opacities=opacityItems()
    for (var i=0;i<choices.length;i++) if (within(item,choices[i].selector)) return choices[i].selector
    for (var j=0;j<numbers.length;j++) if (within(item,numbers[j].numberField.field)) return numbers[j].numberField.field
    for (var k=0;k<opacities.length;k++) if (within(item,opacities[k].slider)) return opacities[k].slider
    var shortcuts=shortcutItems()
    for (var n=0;n<shortcuts.length;n++) {
      var row=shortcuts[n]
      if (row && within(item,row.field)) return row.field
    }
    return item
  }
  function scrollSettingsItem(item) {
    item=settingsFocusTarget(item)
    if (!item || !settingsViewport.visible || !within(item,settingsBody) || settingsViewport.height<=0) return
    var point=item.mapToItem(settingsViewport.contentItem,0,0)
    var padding=Math.min(surface.metrics.sm,settingsViewport.height/4),next=settingsViewport.contentY
    if (point.y-padding<next) next=point.y-padding
    else if (point.y+item.height+padding>next+settingsViewport.height)
      next=point.y+Math.min(item.height,settingsViewport.height)+padding-settingsViewport.height
    settingsViewport.cancelFlick()
    settingsViewport.contentY=Math.max(0,Math.min(Math.max(0,settingsViewport.contentHeight-settingsViewport.height),next))
  }
  function settingsFocusDetails() {
    var item=settingsFocusedItem(),target=settingsFocusTarget(item)
    var result={rect:target ? itemRect(target) : null,activeRect:item ? itemRect(item) : null,key:"",part:""}
    if (!item) return result
    var choices=settingItems(),numbers=numberItems(),opacities=opacityItems()
    for (var i=0;i<choices.length;i++) {
      if (within(item,choices[i])) { result.key=choices[i].modelData.key;result.part=within(item,choices[i].helpButton) ? "help" : "choice";return result }
    }
    for (var j=0;j<numbers.length;j++) {
      if (within(item,numbers[j])) { result.key=numbers[j].modelData.key;result.part=within(item,numbers[j].helpButton) ? "help" : "number";return result }
    }
    for (var p=0;p<opacities.length;p++) {
      if (within(item,opacities[p])) { result.key=opacities[p].modelData.key;result.part=within(item,opacities[p].helpButton) ? "help" : "slider";return result }
    }
    var shortcuts=shortcutItems()
    for (var n=0;n<shortcuts.length;n++) {
      var row=shortcuts[n]
      if (!row || !within(item,row)) continue
      result.key=row.settingKey
      if (within(item,row.helpButton)) {result.part="help";return result}
      var record=row.details(surface.contentItem),parts=["field","apply","clear","default"]
      for (var k=0;k<parts.length;k++) {
        var r=record[parts[k]+"Rect"]
        if (r && result.rect.x+result.rect.width/2>=r.x && result.rect.x+result.rect.width/2<=r.x+r.width
            && result.rect.y+result.rect.height/2>=r.y && result.rect.y+result.rect.height/2<=r.y+r.height) {
          result.part=parts[k]; break
        }
      }
      return result
    }
    if (within(item,resetCancel)) { result.key="reset-settings";result.part="cancel" }
    else if (within(item,resetConfirm)) { result.key="reset-settings";result.part="confirm" }
    else if (within(item,positionRequest)) { result.key="reset-positions";result.part="request" }
    else if (within(item,resetRequest)) { result.key="reset-settings";result.part="request" }
    else if (within(item,bridgeReloadButton)) { result.key="preview-support";result.part="reload" }
    else if (within(item,bridgeLaterButton)) { result.key="preview-support";result.part="later" }
    else if (within(item,settingsHeading.closeButton)) result.part="close"
    return result
  }
  Connections {
    target:surface.contentItem.Window.window
    function onActiveFocusItemChanged() { settingsFocusDelay.restart() }
  }
  Timer { id:settingsFocusDelay; interval:0; onTriggered:surface.scrollSettingsItem(surface.settingsFocusedItem()) }
  component DialogHeading:RowLayout {
    id:heading
    required property string title
    readonly property alias closeButton:headingClose
    Layout.fillWidth:true; Layout.minimumWidth:0
    spacing:surface.metrics.sm
    Text {
      text:heading.title
      textFormat:Text.PlainText
      wrapMode:Text.Wrap
      color:surface.popupColors.text
      font.family:surface.fonts.family; font.pixelSize:surface.fonts.title; font.bold:true
      Layout.fillWidth:true; Layout.minimumWidth:0
    }
    StashActionButton {
      id:headingClose
      animations:surface.animations; animationSpeed:surface.animationSpeed
      iconText:"󰅖"; tooltipText:"Close"; focusable:true
      foreground:surface.popupColors.text
      onClicked:surface.stash.closeDialog()
    }
  }
  component ChoiceRows:Repeater { delegate:SettingChoice {} }
  component SettingsPage:ColumnLayout {
    required property string section
    visible:surface.settingsSection===section
    Layout.fillWidth:true; Layout.minimumWidth:0
    spacing:surface.metrics.panelGap
  }
  component GroupHeading:Ui.PanelSectionHeader {
    Layout.fillWidth:true; Layout.minimumWidth:0
    wrapMode:Text.Wrap; foreground:surface.popupColors.text
  }
  component SettingDropdown:Ui.Dropdown {
    id:selector
    property Controls.Popup boundedPopup:null
    readonly property real popupMargin:Math.min(surface.metrics.sm,surface.usableArea.width/4,surface.usableArea.height/4)
    function findPopup(object) {
      var popup=object as Controls.Popup
      if (popup) return popup
      var children=object.data || object.children || []
      for (var i=0;i<children.length;i++) {
        var found=findPopup(children[i])
        if (found) return found
      }
      return null
    }
    function popupRect() {
      if (!boundedPopup || !boundedPopup.visible || !boundedPopup.parent) return null
      var point=boundedPopup.parent.mapToItem(surface.contentItem,boundedPopup.x,boundedPopup.y)
      return {x:point.x,y:point.y,width:boundedPopup.width,height:boundedPopup.height}
    }
    function popupCurrentRect() {
      if (!boundedPopup || !boundedPopup.visible || !boundedPopup.contentItem) return null
      var list=boundedPopup.contentItem as ListView
      return list && list.currentItem ? surface.itemRect(list.currentItem) : null
    }
    Component.onCompleted: {
      boundedPopup=findPopup(selector)
      if (!boundedPopup) return
      boundedPopup.leftMargin=Qt.binding(function() { return surface.usableArea.x+selector.popupMargin })
      boundedPopup.topMargin=Qt.binding(function() { return surface.usableArea.y+selector.popupMargin })
      boundedPopup.rightMargin=Qt.binding(function() { return surface.canvasWidth-surface.usableArea.x-surface.usableArea.width+selector.popupMargin })
      boundedPopup.bottomMargin=Qt.binding(function() { return surface.canvasHeight-surface.usableArea.y-surface.usableArea.height+selector.popupMargin })
      boundedPopup.height=Qt.binding(function() { return Math.max(0,Math.min(selector.boundedPopup.implicitHeight,surface.usableArea.height-selector.popupMargin*2)) })
    }
  }
  function settingItems() {
    var rows=[],repeaters=[generalRows,placementRows,sizingRows,iconRows,dockRows,previewChromeRows,motionRows,previewRows,floatingUpdateRows,renderingRows,interactionRows]
    for (var i=0;i<repeaters.length;i++) {
      if (!repeaters[i]) continue
      for (var j=0;j<repeaters[i].count;j++) {
        var row=repeaters[i].itemAt(j)
        if (row) rows.push(row)
      }
    }
    return rows
  }
  function previewSettingChoices() {
    var choices={}
    settingItems().forEach(function(item) {
      var row=item as SettingChoice
      if (!row || ["presentation","floatingPreviewInteraction","floatingPreviewKeyboardFocus","floatingPreviewOverlap","floatingPreviewUpdate"].indexOf(row.modelData.key)<0) return
      var popup=row.selector.boundedPopup
      var list=popup ? popup.contentItem as ListView : null
      if (list && list.model) choices[row.modelData.key]=list.model.map(function(option) {
        return [row.selector.optionValue(option),row.selector.optionLabel(option)]
      })
    })
    return choices
  }
  function shortcutItems() {
    var rows=[]
    for(var index=0;index<shortcutRows.count;index++) {
      var row=shortcutRows.itemAt(index) as StashShortcutField
      if(row) rows.push(row)
    }
    if(interactionExitRow) rows.push(interactionExitRow)
    return rows
  }
  component SettingLabel:StashSettingLabel {
    required property var setting
    title:surface.previewMode && setting.previewLabel ? setting.previewLabel : setting.label
    settingKey:setting.key
    config:surface.config
    expanded:surface.settingsHelpKey===settingKey
    foreground:surface.popupColors.text
    onToggle:surface.settingsHelpKey=expanded ? "" : settingKey
  }
  component SettingChoice:GridLayout {
    id:settingRow
    required property var modelData
    readonly property alias selector:settingDropdown
    readonly property alias helpButton:settingLabel.button
    readonly property alias helpDescription:settingHelp
    visible:(["previewSize","previewPlacement","previewTitles"].indexOf(modelData.key)<0 || surface.previewsEnabled)
      && (modelData.key!=="livePreviewCompatibility" || (surface.livePreviewsEnabled && !surface.stash.adaptivePreviews))
      && (modelData.key!=="hoverPreview" || !surface.previewMode)
      && ((modelData.key!=="floatingDirection" && modelData.key!=="floatingAnimation") || surface.floatingMode)
      && (["dockSide","staticDockLock"].indexOf(modelData.key)<0 || surface.config.presentation==="dock")
      && (modelData.key!=="floatingPlacement" || surface.bubbleMode || surface.floatingMode || surface.previewMode)
      && (modelData.key!=="dragMotion" || surface.bubbleMode || surface.floatingMode || surface.previewMode)
      && (modelData.key!=="dockCorners" || (!surface.bubbleMode && !surface.previewMode && surface.dockFrameVisible))
      && (modelData.key!=="dockFrame" || (!surface.bubbleMode && !surface.previewMode))
      && (modelData.key!=="iconShape" || surface.config.iconFrame==="shown")
      && (modelData.key.indexOf("floatingPreview")!==0 || surface.previewMode)
      && (modelData.key!=="floatingPreviewScale" || surface.config.floatingPreviewSizing==="preset")
      && (modelData.key!=="floatingPreviewResizeRate" || surface.config.floatingPreviewSizing!=="preset")
      && (modelData.key!=="floatingPreviewActivation" || surface.config.floatingPreviewInteraction!=="always")
      && (modelData.key!=="floatingPreviewFocusBadge" || (surface.config.floatingPreviewInteraction!=="off" && surface.config.floatingPreviewKeyboard==="click"))
      && (modelData.key!=="floatingPreviewKeyboardFocus" || (surface.config.floatingPreviewInteraction==="always" && surface.config.floatingPreviewKeyboard==="click"))
      && (["floatingPreviewKeyboard","floatingPreviewInteractionFps","floatingPreviewControls","floatingPreviewFullscreen","floatingPreviewInteractionResize"].indexOf(modelData.key)<0 || surface.config.floatingPreviewInteraction!=="off")
    Layout.fillWidth:true; Layout.minimumWidth:0
    columns:width<Style.space(400) ? 1 : 2
    columnSpacing:surface.metrics.sm; rowSpacing:surface.metrics.xxs
    SettingLabel { id:settingLabel; setting:settingRow.modelData }
    SettingDropdown {
      id:settingDropdown
      Layout.minimumWidth:0; Layout.maximumWidth:Math.max(0,settingRow.width); Layout.fillWidth:settingRow.columns===1
      Layout.preferredWidth:settingRow.columns===1 ? settingRow.width : Math.min(surface.metrics.dropdownWidth,settingRow.width*.55)
      showLabel:false
      Accessible.name:settingLabel.title
      readonly property bool passiveClickWithoutInput:settingRow.modelData.key==="floatingPreviewActivation" && surface.config.floatingPreviewInteraction==="off"
      function selectedValue() {
        var current=surface.config[settingRow.modelData.key]
        return passiveClickWithoutInput && current==="click" ? "explicit" : current
      }
      options:{
        const row=settingRow.modelData
        const choices=row.values.map((value,i)=>({value:value,label:row.labels[i]}))
        if(row.key==="floatingPreviewMonitor") {
          surface.stash.snapshot.monitors.forEach(function(m) {
            if(/^[a-zA-Z0-9_.-]{1,128}$/.test(m.name)) choices.push({value:"output:"+m.name,label:m.name})
          })
          const current=selectedValue()
          if(current && !choices.some(option=>option.value===current)) choices.push({value:current,label:current.slice(7)+" (offline)"})
        }
        return choices.filter(option=>!passiveClickWithoutInput || option.value!=="click")
      }
      Component.onCompleted:value=selectedValue()
      Connections {
        target:surface
        function onConfigChanged() { settingDropdown.value=settingDropdown.selectedValue() }
      }
      onChanged:function(value) { surface.stash.setting(settingRow.modelData.key,value) }
    }
    StashSettingDescription { id:settingHelp; label:settingLabel; Layout.columnSpan:settingRow.columns }
  }
  component SettingNumber:GridLayout {
    id:settingRow
    required property var modelData
    readonly property alias numberField:settingNumber
    readonly property alias helpButton:settingLabel.button
    readonly property alias helpDescription:settingHelp
    visible:(modelData.key!=="dockCornerRadius" || (!surface.bubbleMode && !surface.previewMode && surface.dockFrameVisible && surface.config.dockCorners==="custom"))
      && (["previewDelay","previewHideDelay"].indexOf(modelData.key)<0 || surface.previewsEnabled)
    Layout.fillWidth:true; Layout.minimumWidth:0
    columns:width<Style.space(400) ? 1 : 2
    columnSpacing:surface.metrics.sm; rowSpacing:surface.metrics.xxs
    SettingLabel { id:settingLabel; setting:settingRow.modelData }
    Ui.NumberField {
      id:settingNumber
      Layout.minimumWidth:0; Layout.maximumWidth:Math.max(0,settingRow.width); Layout.fillWidth:settingRow.columns===1
      Layout.preferredWidth:settingRow.columns===1 ? settingRow.width : Math.min(surface.metrics.dropdownWidth,settingRow.width*.55)
      fieldWidth:Math.max(0,width)
      from:0; to:settingRow.modelData.maximum; stepSize:settingRow.modelData.stepSize || 1
      value:surface.config[settingRow.modelData.key]===undefined ? settingRow.modelData.defaultValue : surface.config[settingRow.modelData.key]
      foreground:surface.popupColors.text
      onModified:function(value) { surface.stash.setting(settingRow.modelData.key,value) }
    }
    StashSettingDescription { id:settingHelp; label:settingLabel; Layout.columnSpan:settingRow.columns }
  }
  component SettingOpacity:GridLayout {
    id:settingRow
    required property var modelData
    readonly property alias slider:settingSlider
    readonly property alias helpButton:settingLabel.button
    readonly property alias helpDescription:settingHelp
    visible:modelData.key!=="dockOpacity" || (!surface.bubbleMode && !surface.previewMode && surface.dockFrameVisible)
    Layout.fillWidth:true; Layout.minimumWidth:0
    columns:width<Style.space(400) ? 1 : 2
    columnSpacing:surface.metrics.sm; rowSpacing:surface.metrics.xxs
    function save(value) {
      var next=Math.max(0,Math.min(100,Math.round(value)))
      if (next!==settingSlider.value) surface.stash.setting(modelData.key,next)
    }
    SettingLabel { id:settingLabel; setting:settingRow.modelData }
    RowLayout {
      Layout.minimumWidth:0; Layout.maximumWidth:Math.max(0,settingRow.width); Layout.fillWidth:settingRow.columns===1
      Layout.preferredWidth:settingRow.columns===1 ? settingRow.width : Math.min(surface.metrics.dropdownWidth,settingRow.width*.55)
      spacing:surface.metrics.sm
      Ui.PanelSlider {
        id:settingSlider
        Layout.fillWidth:true; Layout.minimumWidth:0
        minimum:0; maximum:100; step:1; integer:true
        value:surface.config[settingRow.modelData.key]===undefined ? 100 : surface.config[settingRow.modelData.key]
        bar:QtObject {
          property color foreground:surface.popupColors.text
          property color background:surface.popupColors.background
        }
        activeFocusOnTab:true
        Accessible.role:Accessible.Slider
        Accessible.name:settingLabel.title
        Accessible.description:Math.round(liveValue)+"%"
        Accessible.onIncreaseAction:settingRow.save(value+1)
        Accessible.onDecreaseAction:settingRow.save(value-1)
        onDraggingChanged:if(dragging) forceActiveFocus(Qt.MouseFocusReason)
        // Keep dragging local; writing each motion event would repeatedly
        // persist the host settings and refresh the stash snapshot.
        onReleased:function(value) { settingRow.save(value) }
        Keys.onPressed:function(event) {
          if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return
          var next=value,step=event.modifiers & Qt.ShiftModifier ? 10 : 1
          if (event.key===Qt.Key_Home) next=minimum
          else if (event.key===Qt.Key_End) next=maximum
          else if (event.key===Qt.Key_Right) next+=mirrored ? -step : step
          else if (event.key===Qt.Key_Left) next+=mirrored ? step : -step
          else if (event.key===Qt.Key_Up) next+=step
          else if (event.key===Qt.Key_Down) next-=step
          else if (event.key===Qt.Key_PageUp) next+=10
          else if (event.key===Qt.Key_PageDown) next-=10
          else return
          settingRow.save(next);event.accepted=true
        }
        Rectangle {
          anchors.fill:parent; radius:Style.cornerRadius
          visible:settingSlider.activeFocus
          color:"transparent"; border.width:Style.normalBorderWidth; border.color:surface.popupColors.text
        }
      }
      TextMetrics { id:percentMeasure; font:percentLabel.font; text:"100%" }
      Text {
        id:percentLabel
        Layout.preferredWidth:percentMeasure.advanceWidth
        text:Math.round(settingSlider.liveValue)+"%"; textFormat:Text.PlainText
        horizontalAlignment:Text.AlignRight
        color:surface.popupColors.text
        font.family:surface.fonts.family; font.pixelSize:surface.fonts.body
      }
    }
    StashSettingDescription { id:settingHelp; label:settingLabel; Layout.columnSpan:settingRow.columns }
  }
  function details() {
    var menuDetails=contextMenu.details()
    var currentDialog=menuDetails.opened ? {x:menuDetails.rect.x,y:menuDetails.rect.y,width:menuDetails.rect.width,height:menuDetails.rect.height,visible:menuDetails.visible,rendered:menuDetails.rendered,progress:menuDetails.progress}
      : {x:dialog.x,y:dialog.y,width:dialog.width,height:dialog.height,visible:dialogOpen && dialogReveal>0.999,rendered:dialog.visible,progress:dialogReveal}
    var points = [], exiting=[]
    for (var i = 0; i < bubbles.count; i++) {
      var b = bubbles.itemAt(i) as StashIcon
      if (b) (b.retiring ? exiting : points).push({key:b.group.key, x:b.x, y:b.y, width:b.width, height:b.height,
        shape:b.iconShape, radius:b.hitRadius,animating:b.positionAnimating,held:b.positionHeld,appearance:b.appearance()})
    }
    // Closed settings carry no usable hit targets. Omit their per-output
    // geometry so a multi-monitor status reply stays within Qt's IPC buffer.
    const showSettings=renderDialogKind==="settings"
    var controls = [],openHelpRect=null
    var rows=showSettings ? settingItems() : []
    for (var j=0;j<rows.length;j++) {
      var row=rows[j] as SettingChoice
      if (row && row.visible && row.modelData.key===settingsHelpKey) openHelpRect=itemRect(row.helpDescription)
      if (row) controls.push({helpButton:itemRect(row.helpButton),key:row.modelData.key,section:(row.parent as SettingsPage).section,value:row.selector.value,
        open:row.selector.popupOpen,visible:row.visible,rect:itemRect(row.selector),popupRect:row.selector.popupRect(),
        popupCurrentRect:row.selector.popupCurrentRect()})
    }
    var opacityControls=[]
    var opacityRows=opacityItems()
    for (var k=0;k<opacityRows.length;k++) {
      var opacityRow=opacityRows[k] as SettingOpacity
      if (opacityRow && opacityRow.visible && opacityRow.modelData.key===settingsHelpKey) openHelpRect=itemRect(opacityRow.helpDescription)
      if (opacityRow) opacityControls.push({helpButton:itemRect(opacityRow.helpButton),section:"appearance",key:opacityRow.modelData.key,value:opacityRow.slider.value,
        liveValue:Math.round(opacityRow.slider.liveValue),visible:opacityRow.visible,rect:itemRect(opacityRow.slider),
        knobSize:opacityRow.slider.knobSize,dragging:opacityRow.slider.dragging})
    }
    var shortcutControls=[]
    var shortcutFields=showSettings ? shortcutItems() : []
    for (var n=0;n<shortcutFields.length;n++) {
      var shortcut=shortcutFields[n]
      if (shortcut && shortcut.visible && shortcut.settingKey===settingsHelpKey) openHelpRect=itemRect(shortcut.helpDescription)
      if (shortcut) shortcutControls.push(Object.assign({helpButton:itemRect(shortcut.helpButton),section:"shortcuts",visible:shortcut.visible},shortcut.details(surface.contentItem)))
    }
    var numericControls=[],numericItems=showSettings ? numberItems() : [],focusDetails=settingsFocusDetails()
    for (var q=0;q<numericItems.length;q++) {
      var number=numericItems[q] as SettingNumber
      if (number && number.visible && number.modelData.key===settingsHelpKey) openHelpRect=itemRect(number.helpDescription)
      if (number) numericControls.push({helpButton:itemRect(number.helpButton),section:number.modelData.section,key:number.modelData.key,value:number.numberField.value,
        visible:number.visible,rect:itemRect(number.numberField.field)})
    }
    return {screen:screen.name,workspaceId:activeWorkspaceId, width:width, height:height, eligible:windows.length,
      workspaceState:{snapshot:monitor && monitor.activeWorkspace ? Model.workspaceKey(monitor.activeWorkspace) : null,
        live:liveMonitor && liveMonitor.activeWorkspace ? Model.workspaceKey(liveMonitor.activeWorkspace) : null},
      input:{regions:inputMask.regions.map(function(r) { return {x:r.x,y:r.y,width:r.width,height:r.height,radius:r.radius} }),
        bubbles:surface.bubbleRegions.map(function(r) { return {x:r.x,y:r.y,width:r.width,height:r.height,radius:r.radius} })},
      groups:groups.length, visible:visible, keyboardOpen:keyboardOpen,retainingPointerFocus:retainingPointerFocus,
      nativeKeyboardActive:!!surface.contentItem.Window.window && surface.contentItem.Window.window.active,bubbles:points,exitingBubbles:exiting,createdBubbles:createdBubbles,
      motion:{mode:animations,speed:animationSpeed,exitSerial:exitSerial,completedExits:completedExits,createdShelfIcons:createdShelfIcons,dialogFrames:dialogFrames,shelfBusy:shelfModel.busy,bubbleBusy:bubblesModel.busy,dialogProgress:dialogReveal,dragWorld:motionWorld.details()},
      usableArea:usableArea,
      shelf:{x:shelf.x,y:shelf.y,width:shelf.width,height:shelf.height,side:dockSide,radius:shelf.radius,frameVisible:dockFrameVisible,background:String(shelf.color),
        locked:staticDockLocked,held:staticPlacement.held,dragging:staticPlacement.dragging,
        position:Math.round(staticPlacement.position*10000),positionKey:staticPlacement.positionKey,
        borderWidth:Math.max(shelf.borderLeft,shelf.borderRight,shelf.borderTop,shelf.borderBottom),
        insets:{left:shelf.insetLeft,right:shelf.insetRight,top:shelf.insetTop,bottom:shelf.insetBottom},feedback:shelfFeedback.details(),
        contentWidth:dockViewport.contentWidth,viewportWidth:dockViewport.width,contentX:dockViewport.contentX,
        contentHeight:dockViewport.contentHeight,viewportHeight:dockViewport.height,contentY:dockViewport.contentY,
        icons:shelfIcons(false),exitingIcons:shelfIcons(true),progress:shelf.reveal,
        animating:shelfWidthAnimation.running || shelfHeightAnimation.running || shelfRevealAnimation.running},
      dialog:currentDialog,contextMenu:menuDetails,
      pickerCount:picker.count, picker:itemRect(picker),
      settingControls:controls,
      settingSections:surface.settingsSections.map(function(section,index) {
        var button=sectionButtons.itemAt(index)
        return {key:section.value,title:section.label,visible:true,active:section.value===surface.settingsSection,rect:button ? itemRect(button) : null}
      }),
      settingsNavigation:{current:surface.settingsSection,compact:dialog.compactNavigation,rect:itemRect(settingsSectionMenu),
        menuRect:settingsSectionMenu.popupRect(),helpKey:surface.settingsHelpKey,helpRect:openHelpRect},
      settingsScroll:{rect:itemRect(settingsViewport),contentY:settingsViewport.contentY,contentHeight:settingsViewport.contentHeight,
        focusedRect:focusDetails.rect,activeFocusRect:focusDetails.activeRect,focusedKey:focusDetails.key,focusedPart:focusDetails.part,
        scrollbarRect:itemRect(settingsScrollbar),thumbRect:itemRect(settingsScrollbar.contentItem)},shortcutControls:shortcutControls,
      settingsError:{visible:settingsErrorText.visible,rect:itemRect(settingsErrorText),text:settingsErrorText.text,lineCount:settingsErrorText.lineCount},
      bridgeSupport:{visible:bridgeUpdatePane.visible,rect:itemRect(bridgeUpdatePane),text:bridgeStatusText.text,
        textRect:itemRect(bridgeStatusText),reloadRect:itemRect(bridgeReloadButton),reloadVisible:bridgeReloadButton.visible,reloadEnabled:bridgeReloadButton.enabled,
        laterRect:itemRect(bridgeLaterButton),laterVisible:bridgeLaterButton.visible,busy:stash.bridgeReloadBusy},
      reset:{confirming:stash.resetConfirmation,busy:stash.resetBusy,serial:stash.resetSerial,
        requestEnabled:resetRequest.enabled,confirmEnabled:resetConfirm.enabled,
        requestRect:itemRect(resetRequest),positionRect:itemRect(positionRequest),cancelRect:itemRect(resetCancel),confirmRect:itemRect(resetConfirm),confirmationRect:itemRect(resetPane)},
      opacityControls:opacityControls,numberControls:numericControls,
      cornerControl:{visible:radiusRow.visible,value:radiusRow.numberField.value,rect:itemRect(radiusRow.numberField.field)},
      floatingDock:floatingDock.details(),
      floatingPreviews:floatingPreviews.details(),
      preview:windowPreview.details(),
      actions:{here:contextMenu.actionRect("here"),original:contextMenu.actionRect("original"),settings:contextMenu.actionRect("settings")},
      theme:{background:String(surface.popupColors.background),foreground:String(surface.popupColors.text),
        accent:String(Commons.Color.accent),fontFamily:surface.fonts.family,bodySize:surface.fonts.body,radius:Style.cornerRadius}}
  }
  function shelfIcons(retiring) {
    var result=[]
    for (var i=0;i<dockIcons.count;i++) {
      var icon=dockIcons.itemAt(i) as StashIcon
      if (icon && icon.retiring===retiring) result.push(Object.assign(itemRect(icon),{key:icon.group.key,appearance:icon.appearance()}))
    }
    return result
  }
  onAnimationsChanged:if (!Motion.full(animations)) {
    shelfWidthAnimation.complete(); shelfHeightAnimation.complete()
    if (animations==="off") { dialogAnimation.complete(); shelfRevealAnimation.complete() }
  }
  onKeyboardOpenChanged: {
    focusPrimed = false
    if (keyboardOpen) primeFocus.restart()
  }
  onDialogOpenChanged: {
    dialogFrames=0
    refreshInputMask()
    if (dialogOpen) floatingDock.close()
    else {
      settingsHelpKey=""
      settingsSectionMenu.close()
      var rows=settingItems()
      for (var i=0;i<rows.length;i++) {
        var row=rows[i] as SettingChoice
        if (row) row.selector.close()
      }
    }
  }
  Timer { id: primeFocus; interval: 70; onTriggered: surface.focusPrimed = true }
  color: "transparent"
  anchors { top: true; left: true; bottom: true; right: true }
  exclusionMode: ExclusionMode.Ignore
  WlrLayershell.namespace: previewMode && (config.floatingPreviewInteraction==="on" || config.floatingPreviewInteraction==="always"
    || (config.floatingPreviewSizing!=="preset" && config.floatingPreviewLock!=="locked")) && !dialogOpen && !contextMenuOpen
    ? "omarchy-window-stash-interactive-previews" : "omarchy-window-stash"
  WlrLayershell.layer: WlrLayer.Top
  // A nonfocusable icon layer can make Hyprland's popup/close fallback focus
  // its last hidden window. Stay on-demand only when no public window can
  // receive that fallback; public apps and native preview input keep focus.
  WlrLayershell.keyboardFocus: keyboardOpen
    ? (focusPrimed ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.Exclusive)
    : retainingPointerFocus || (!previewInteractionOwnsScreen && !stash.alwaysPreviewActiveId && !publicWindowFocused) ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
  visible: retainingPointerFocus || shelfModel.count>0 || shelf.reveal>0 || bubblesModel.count>0 || dialogReveal>0 || dialogOpen || floatingDock.present || floatingPreviews.present || contextMenu.visible || windowPreview.visible
  mask: Region {
    id: inputMask
    // Keep motion on this surface during a drag, including the gaps between
    // small animated regions. Restore click-through immediately on release.
    regions: surface.dialogOpen || surface.bubbleHeld || floatingDock.held || floatingPreviews.held || staticPlacement.held ? [dialogRegion]
      : (surface.floatingMode ? floatingDock.inputRegions : surface.bubbleMode ? surface.bubbleRegions
          : surface.previewMode ? floatingPreviews.inputRegions
          : surface.config.presentation==="dock" && surface.groups.length>0 ? [shelfRegion] : [])
        .concat(surface.contextMenuOpen ? [contextRegion] : [])
        .concat(windowPreview.opened ? [previewRegion] : [])
  }
  // Native dropdown popups may extend beyond the card. While a dialog is
  // open, its surface owns the screen, just like Omarchy's keyboard panels.
  Region { id: dialogRegion; width: surface.width; height: surface.height; onChanged:surface.refreshInputMask() }
  Region { id: shelfRegion; item: shelf; radius:shelf.radius; onChanged:surface.refreshInputMask() }
  Region { id:previewRegion; item:windowPreview; radius:windowPreview.cornerRadius; onChanged:surface.refreshInputMask() }
  Region { id: contextRegion; item:contextMenu; radius:contextMenu.radius; onChanged:surface.refreshInputMask() }

  StashDockSurface {
    id: shelf
    frameOpacity:shelfFeedback.opacityProgress
    HoverHandler { id:shelfHover }
    StashFeedback {
      id:shelfFeedback
      animations:surface.animations; animationSpeed:surface.animationSpeed
      idleOpacity:(surface.config.dockOpacity === undefined ? 100 : surface.config.dockOpacity)/100
      hot:shelf.enabled && shelfHover.hovered
    }
    readonly property var frameSpec: Border.surfaceSpec("popups", "border", surface.popupColors.border, Style.normalBorderWidth)
    readonly property real frameLeft: Border.left(frameSpec)
    readonly property real frameRight: Border.right(frameSpec)
    readonly property real frameTop: Border.top(frameSpec)
    readonly property real frameBottom: Border.bottom(frameSpec)
    readonly property real crossInset:surface.dockInset + (surface.verticalDock ? Math.min(frameLeft,frameRight) : Math.min(frameTop,frameBottom))
    readonly property real thickness:surface.staticIconSize + surface.dockInset*2 + (surface.verticalDock ? frameLeft+frameRight : frameTop+frameBottom)
    readonly property real targetRadius:Model.dockRadius(surface.config.dockCorners,surface.config.dockCornerRadius,Style.cornerRadius,thickness,thickness)
    readonly property real endInset:Model.dockEndInset(targetRadius,crossInset,Math.max(frameLeft,frameRight,frameTop,frameBottom))
    // Retain these insets when the frame is hidden so toggling it keeps positions.
    readonly property real insetLeft:Math.max(surface.dockInset+frameLeft,surface.verticalDock ? 0 : endInset)
    readonly property real insetRight:Math.max(surface.dockInset+frameRight,surface.verticalDock ? 0 : endInset)
    readonly property real insetTop:Math.max(surface.dockInset+frameTop,surface.verticalDock ? endInset : 0)
    readonly property real insetBottom:Math.max(surface.dockInset+frameBottom,surface.verticalDock ? endInset : 0)
    property real reveal:surface.config.presentation==="dock" && surface.groups.length>0 ? 1 : 0
    visible:shelfModel.count>0 || reveal>0
    enabled:surface.config.presentation==="dock" && surface.groups.length>0
    opacity:reveal
    Behavior on reveal { NumberAnimation { id:shelfRevealAnimation; duration:Motion.duration(surface.animations,180,100,surface.animationSpeed); easing.type:Easing.OutCubic } }
    readonly property var geometry: Model.staticDockRect(surface.usableArea, surface.dockSide,
      dockRow.implicitWidth + insetLeft + insetRight,
      dockRow.implicitHeight + insetTop + insetBottom,
      Math.max(Style.gapsOut, surface.metrics.lg), surface.metrics.popupPadding)
    width: geometry.width
    height: geometry.height
    x:Model.staticDockRect(surface.usableArea,surface.dockSide,width,height,staticPlacement.gap,staticPlacement.longMargin,staticPlacement.position).x
    y:Model.staticDockRect(surface.usableArea,surface.dockSide,width,height,staticPlacement.gap,staticPlacement.longMargin,staticPlacement.position).y
    onXChanged:surface.refreshInputMask()
    onYChanged:surface.refreshInputMask()
    Behavior on width { enabled:!surface.sizeResizing && !staticPlacement.held; NumberAnimation { id:shelfWidthAnimation; duration:Motion.move(surface.animations,surface.animationSpeed); easing.type:Easing.OutCubic } }
    Behavior on height { enabled:!surface.sizeResizing && !staticPlacement.held; NumberAnimation { id:shelfHeightAnimation; duration:Motion.move(surface.animations,surface.animationSpeed); easing.type:Easing.OutCubic } }
    radius: !surface.dockFrameVisible ? 0 : Model.dockRadius(surface.config.dockCorners, surface.config.dockCornerRadius, Style.cornerRadius, width, height)
    onRadiusChanged: surface.refreshInputMask()
    color: surface.dockFrameVisible ? surface.popupColors.background : "transparent"
    borderSpec: surface.dockFrameVisible ? frameSpec : Border.none()
    MouseArea {
      id:shelfPointer
      anchors.fill:parent
      z:1
      enabled:staticPlacement.movable
      acceptedButtons:Qt.LeftButton
      preventStealing:true
      cursorShape:pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
      property point start
      property bool dragging:false
      property bool canceledGesture:false
      onPressed:function(mouse) {
        var point=dockViewport.mapFromItem(shelf,mouse.x,mouse.y)
        if (point.x>=0 && point.y>=0 && point.x<dockViewport.width && point.y<dockViewport.height) {
          for (var i=0;i<dockIcons.count;i++) {
            var icon=dockIcons.itemAt(i) as StashIcon
            if (!icon || !icon.visible || !icon.enabled) continue
            var local=icon.mapFromItem(shelf,mouse.x,mouse.y)
            if (local.x>=0 && local.y>=0 && local.x<icon.width && local.y<icon.height) {
              mouse.accepted=false
              return
            }
          }
        }
        start=Qt.point(mouse.x,mouse.y);dragging=false;canceledGesture=false
        staticPlacement.press()
      }
      onPositionChanged:function(mouse) {
        if (!pressed || canceledGesture) return
        var dx=mouse.x-start.x,dy=mouse.y-start.y
        if (dragging || Math.abs(dx)+Math.abs(dy)>6) { dragging=true;staticPlacement.move(dx,dy) }
      }
      onReleased:staticPlacement.release()
      onCanceled:staticPlacement.release()
    }
    Widgets.ClippingRectangle {
      anchors.fill:parent
      radius:shelf.radius
      color:"transparent"
      contentInsideBorder:false
      border.color:"transparent"
      border.width:surface.dockFrameVisible ? Math.max(shelf.frameLeft,shelf.frameRight,shelf.frameTop,shelf.frameBottom) : 0
      Flickable {
        id: dockViewport
        interactive:!staticPlacement.movable
        anchors.fill: parent
        anchors.leftMargin: shelf.insetLeft
        anchors.rightMargin: shelf.insetRight
        anchors.topMargin: shelf.insetTop
        anchors.bottomMargin: shelf.insetBottom
        contentWidth: surface.verticalDock ? width : dockRow.implicitWidth
        contentHeight: surface.verticalDock ? dockRow.implicitHeight : height
        clip: true
        flickableDirection: surface.verticalDock ? Flickable.VerticalFlick : Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        Connections {
          target: surface
          function onDockSideChanged() { dockViewport.cancelFlick(); dockViewport.contentX = 0; dockViewport.contentY = 0 }
        }
        Item {
          id: dockRow
          readonly property real step:surface.staticIconSize+surface.dockGap
          // The final outgoing icons retain their space until their fade ends.
          readonly property int layoutCount:shelfModel.activeKeys.length || shelfModel.count
          readonly property real length:Model.dockLength(layoutCount,surface.staticIconSize,surface.dockGap)
          implicitWidth:surface.verticalDock ? surface.staticIconSize : length
          implicitHeight:surface.verticalDock ? length : surface.staticIconSize
          width:implicitWidth; height:implicitHeight
          Repeater {
            id: dockIcons
            model: shelfModel
            delegate: StashAnimatedIcon {
              id:shelfIcon
              required property string groupKey
              required retiring
              readonly property int liveIndex:shelfModel.activeKeys.indexOf(groupKey)
              property int lastSlot:0
              onLiveIndexChanged:if (liveIndex>=0) lastSlot=liveIndex
              x:surface.verticalDock ? 0 : Math.max(0,liveIndex>=0 ? liveIndex : lastSlot)*dockRow.step
              y:surface.verticalDock ? Math.max(0,liveIndex>=0 ? liveIndex : lastSlot)*dockRow.step : 0
              Behavior on x { enabled:!surface.sizeResizing; NumberAnimation { id:shelfXAnimation; duration:Motion.move(surface.animations,surface.animationSpeed); easing.type:Easing.OutCubic } }
              Behavior on y { enabled:!surface.sizeResizing; NumberAnimation { id:shelfYAnimation; duration:Motion.move(surface.animations,surface.animationSpeed); easing.type:Easing.OutCubic } }
              Connections {
                target:surface
                function onSizeResizingChanged() { if (surface.sizeResizing) { shelfXAnimation.complete();shelfYAnimation.complete() } }
              }
              group:shelfModel.dataByKey[groupKey] || ({key:groupKey,app:"",title:"",windows:[]})
              animations:surface.animations; animationSpeed:surface.animationSpeed
              sizeScale:surface.staticScale
              idleOpacity:surface.iconIdleOpacity
              onExited:function(frames) { surface.recordExit("dock",groupKey,frames) }
              Component.onCompleted: { surface.createdShelfIcons++; if (liveIndex>=0) lastSlot=liveIndex }
              enabled:!retiring && surface.config.presentation==="dock"
              draggable:staticPlacement.movable && !surface.stash.groupClosing(group)
              dragCursor:draggable
              positionHeld:staticPlacement.held
              onDragHeld:function(pressed) { if (pressed) staticPlacement.press(); else staticPlacement.release() }
              onMoved:function(dx,dy) { staticPlacement.move(dx,dy) }
              onDragFinished:staticPlacement.release()
              frameVisible: surface.config.iconFrame === "shown"
              iconShape: surface.config.iconShape || "auto"
              previewEnabled:surface.previewsEnabled
              onHovered:function(value) { windowPreview.request(group,shelfIcon,value,"dock",surface.itemRect(shelf)) }
              onPointerPressed:windowPreview.dismiss(true)
              onActivated: surface.stash.selectGroup(group, surface.screen.name)
              onCloseRequested:surface.stash.closeGroup(group,surface.screen.name)
      onContextRequested:function(x,y) { surface.stash.openContext(group,surface.screen.name,shelfIcon.mapToItem(surface.contentItem,x,y)) }
            }
          }
        }
      }
    }
  }
  Repeater {
    id: bubbles
    model: bubblesModel
    delegate: StashAnimatedIcon {
      id: bubbleIcon
      required property string groupKey
      required retiring
      required property int index
      group:bubblesModel.dataByKey[groupKey] || ({key:groupKey,app:"",title:"",windows:[]})
      animations:surface.animations; animationSpeed:surface.animationSpeed
      idleOpacity:surface.iconIdleOpacity
      previewEnabled:surface.previewsEnabled
      onHovered:function(value) { windowPreview.request(group,bubbleIcon,value,"bubble",null) }
      onExited:function(frames) { surface.recordExit("bubbles",groupKey,frames) }
      enabled:!retiring && surface.bubbleMode
      onRetiringChanged: {
        if (retiring) unregisterBody()
        else registerBody()
        surface.refreshInputMask()
      }
      bubble: true
      property real activeSize:48
      width:activeSize
      sizeScale:activeSize/48
      frameVisible: surface.config.iconFrame === "shown"
      onFrameVisibleChanged: surface.refreshInputMask()
      iconShape: surface.config.iconShape || "auto"
      readonly property bool held:positionHeld
      property bool registered:false
      property bool initialized:false
      Connections {
        target:surface.stash
        function onPositionsReset() {
          bubbleIcon.unregisterBody()
          bubbleIcon.initialized=false
          // All old bodies must leave the collision map before we pack again.
          Qt.callLater(bubbleIcon.placeAfterReset)
        }
      }
      function placeAfterReset() {registerBody();initialized=true}
      function resizeBody() {
        if (!initialized || retiring || positionHeld || activeSize===surface.floatingIconSize) return
        var previous=[x,y]
        unregisterBody()
        activeSize=surface.floatingIconSize
        var at=bubblesModel.activeKeys.indexOf(groupKey)
        var target=surface.snapFloating && at>=0 ? surface.bubbleTargets[at] : null
        var point=target || Model.floatingPosition(previous,surface.canvasWidth,surface.canvasHeight,surface.usableArea,
          surface.snapFloating,width,width)
        x=point[0]; y=point[1]
        surface.dragWorld.add(groupKey,x,y,width,height); registered=true
        var body=surface.dragWorld.body(groupKey)
        if (body) { x=body.x;y=body.y }
        updateFrozen(); surface.refreshInputMask()
      }
      Timer { id:bubbleSizeUpdate; interval:0; onTriggered:bubbleIcon.resizeBody() }
      onPositionHeldChanged:if (!positionHeld) bubbleSizeUpdate.restart()
      property string lastSaved:""
      onXChanged: surface.refreshInputMask()
      onYChanged: surface.refreshInputMask()
      property Region hitRegion: StashIconRegion {
        originX:bubbleIcon.x; originY:bubbleIcon.y; size:bubbleIcon.retiring ? 0 : bubbleIcon.width
        cornerRadius:bubbleIcon.hitRadius; iconShape:bubbleIcon.inputShape
        onChanged:surface.refreshInputMask()
      }
      function registerBody() {
        if (registered || retiring || !surface.bubbleMode) return
        var at=Math.max(0,bubblesModel.activeKeys.indexOf(groupKey))
        var initial=initialized ? [x,y] : surface.bubbleTargets[at]
          || Model.bubblePosition(surface.savedPositions[groupKey],at,surface.canvasWidth,surface.canvasHeight,bubblesModel.activeKeys.length,width)
        if (!initialized && !surface.savedPositions[groupKey]) {
          var slot=surface.dragWorld.availablePosition(groupKey,initial[0],initial[1],width,height)
          initial=[slot.x,slot.y]
        }
        x=initial[0];y=initial[1]
        lastSaved=JSON.stringify(surface.savedPositions[groupKey] || null)
        surface.dragWorld.add(groupKey,x,y,width,height)
        registered=true
        var body=surface.dragWorld.body(groupKey)
        if (body) { x=body.x;y=body.y;positionHeld=body.held;positionAnimating=body.moving }
        updateFrozen()
      }
      function unregisterBody() {
        if (!registered) return
        if (surface.dragWorld) surface.dragWorld.remove(groupKey)
        registered=false
        positionHeld=false;positionAnimating=false;surface.updateBubbleGrab()
      }
      function updateFrozen() {
        if (!registered) return
        var ownsMenu=surface.contextMenuOpen && surface.stash.contextGroup && surface.stash.contextGroup.key===groupKey
        surface.dragWorld.freeze(groupKey,surface.stash.dialogKind!=="" || Boolean(ownsMenu) || surface.stash.groupClosing(group))
      }
      function applySaved() {
        if (!registered || retiring) return
        var saved=surface.savedPositions[groupKey],stamp=JSON.stringify(saved || null)
        if (stamp===lastSaved) return
        lastSaved=stamp
        var draft=surface.bubbleDrafts[groupKey]
        // Old controller acknowledgements cannot undo a newer resting point.
        if (draft && JSON.stringify(draft)!==stamp) {
          if (surface.stash.positionPending(groupKey)) return
          var next=Object.assign({},surface.bubbleDrafts);delete next[groupKey];surface.bubbleDrafts=next
        }
        var body=surface.dragWorld.body(groupKey)
        if (!body || body.held || body.moving || body.frozen) return
        var at=bubblesModel.activeKeys.indexOf(groupKey),target=at>=0 ? surface.bubbleTargets[at] : null
        if (target) surface.dragWorld.sync(groupKey,target[0],target[1],width,height)
      }
      onPointerPressed:function(button) { windowPreview.dismiss(true); if (registered && button!==Qt.LeftButton) surface.dragWorld.cancel(groupKey,false) }
      onDragHeld:function(pressed) {
        if (!registered) return
        if (pressed && !surface.stash.groupClosing(group)) surface.dragWorld.press(groupKey)
        else { positionHeld=false;surface.updateBubbleGrab() }
      }
      onActivated: { if (activeSize!==surface.floatingIconSize) { surface.dragWorld.cancel(groupKey,false);return }; if (!surface.stash.groupClosing(group)) { surface.dragWorld.cancel(groupKey,false);surface.stash.selectGroup(group,surface.screen.name) } }
      onCloseRequested: { surface.dragWorld.cancel(groupKey,false);surface.stash.closeGroup(group,surface.screen.name) }
      onContextRequested:function(x,y) {
        surface.dragWorld.cancel(groupKey,false)
        surface.stash.openContext(group,surface.screen.name,bubbleIcon.mapToItem(surface.contentItem,x,y))
      }
      onMoved:function(dx,dy) { if (registered) surface.dragWorld.drag(groupKey,x+dx,y+dy) }
      onDragFinished:if (registered) surface.dragWorld.release(groupKey)
      Component.onCompleted: {
        surface.createdBubbles++
        activeSize=surface.floatingIconSize
        registerBody();initialized=true
        var next=surface.bubbleRegions.slice();next.push(hitRegion);surface.bubbleRegions=next
      }
      Component.onDestruction: {
        unregisterBody()
        surface.bubbleRegions=surface.bubbleRegions.filter(function(r) { return r!==hitRegion })
      }
      Connections {
        target:surface
        function onSavedPositionsChanged() { bubbleIcon.applySaved() }
        function onFloatingIconSizeChanged() { bubbleSizeUpdate.restart() }
      }
      Connections {
        target:surface.stash
        function onContextGroupChanged() { bubbleIcon.updateFrozen() }
        function onContextOpenChanged() { bubbleIcon.updateFrozen() }
        function onDialogKindChanged() { bubbleIcon.updateFrozen() }
        function onPendingCloseIdsChanged() { bubbleIcon.updateFrozen() }
      }
    }
  }

  StashFloatingDock {
    id:floatingDock
    onInputChanged: surface.refreshInputMask()
    onIconExited:function(key,frames) { surface.recordExit("floating",key,frames) }
    width:surface.canvasWidth
    height:surface.canvasHeight
    stash:surface.stash
    preview:windowPreview
    dragWorld:surface.dragWorld
    hostWindow:surface
    monitor:surface.monitor
    screenName:surface.screen.name
    config:surface.config
    groups:surface.groups
    windows:surface.windows
    savedPosition:surface.savedPositions["dock:floating"]
    active:surface.floatingMode && surface.groups.length > 0
  }

  StashFloatingPreviews {
    id:floatingPreviews
    width:surface.canvasWidth; height:surface.canvasHeight
    stash:surface.stash
    config:surface.config
    area:surface.usableArea
    coordinateRoot:surface.contentItem
    screenName:surface.screen.name
    monitor:surface.monitor
    savedPositions:surface.stash.snapshot.positions[Model.staticDockMonitorKey(surface.monitor || ({name:surface.screen.name}))] || ({})
    groups:surface.groups
    active:surface.previewMode && surface.previewOutput && surface.groups.length>0
    blocked:surface.stash.contextOpen || surface.stash.dialogKind!==""
    captureAllowed:surface.previewOutput && surface.stash.captureAllowedFor(surface.screen.name)
    onInputChanged:surface.refreshInputMask()
  }

  MouseArea {
    anchors.fill: parent
    visible: surface.dialogOpen
    onClicked: surface.stash.closeDialog()
  }
  Ui.BorderSurface {
    id: dialog
    readonly property bool settingsMode:surface.renderDialogKind==="settings"
    readonly property bool compact:surface.usableArea.width<Style.space(440) || surface.usableArea.height<Style.space(400)
    readonly property real outerPadding:Math.max(0,Math.min(compact ? surface.metrics.sm : surface.metrics.popupPadding,
      surface.usableArea.width/4,surface.usableArea.height/4))
    readonly property real innerPadding:Math.max(0,Math.min(compact ? surface.metrics.sm : surface.metrics.popupPadding,
      surface.usableArea.width/8,surface.usableArea.height/8))
    readonly property bool compactNavigation:width<Style.space(660) || availableHeight<Style.space(330)
    readonly property real availableHeight:Math.max(0,surface.usableArea.height-outerPadding*2)
    readonly property real bodyHeight:Math.max(0,availableHeight-innerPadding*2-borderTop-borderBottom)
    visible:surface.dialogOpen || surface.dialogReveal>0
    enabled:surface.dialogOpen
    opacity:surface.dialogReveal
    scale:Motion.full(surface.animations) ? 0.97+surface.dialogReveal*0.03 : 1
    width:Math.max(0,Math.min(Style.space(settingsMode ? 744 : 560),surface.usableArea.width-outerPadding*2))
    // Keep navigation stationary when switching pages or expanding a setting.
    height:Math.max(0,Math.min(availableHeight,(settingsMode ? Style.space(440) : contents.implicitHeight)+innerPadding*2+borderTop+borderBottom))
    x:surface.usableArea.x+(surface.usableArea.width-width)/2
    y:surface.usableArea.y+(surface.usableArea.height-height)/2
    radius: Style.cornerRadius
    color: surface.popupColors.background
    borderSpec: Border.surfaceSpec("popups", "border", surface.popupColors.border, Style.normalBorderWidth)
    focus: surface.dialogOpen
    onVisibleChanged: if (visible) Qt.callLater(function() {
      if (search.visible) search.forceActiveFocus()
      else dialog.forceActiveFocus()
    })
    Keys.onEscapePressed: {
      if (surface.stash.resetConfirmation) surface.stash.cancelResetSettings()
      else if (surface.settingsHelpKey!=="") surface.settingsHelpKey=""
      else surface.stash.closeDialog()
    }
    MouseArea { anchors.fill: parent } // Keep clicks on card padding inside the dialog.
    ColumnLayout {
      id: contents
      x:dialog.innerPadding+dialog.borderLeft
      y:dialog.innerPadding+dialog.borderTop
      width:Math.max(0,dialog.width-dialog.innerPadding*2-dialog.borderLeft-dialog.borderRight)
      height:Math.max(0,dialog.height-dialog.innerPadding*2-dialog.borderTop-dialog.borderBottom)
      spacing: surface.metrics.rowGap
      DialogHeading {
        visible:!dialog.settingsMode
        title:surface.renderDialogKind==="picker" ? "Stashed windows" : "Window Stash"
      }
      Ui.PanelSeparator { visible:!dialog.settingsMode; Layout.fillWidth:true; foreground:surface.popupColors.text }
      Text {
        visible:!dialog.settingsMode && surface.stash.lastError!==""
        text:surface.stash.lastError
        textFormat:Text.PlainText
        color:Commons.Color.urgent
        font.family:surface.fonts.family; font.pixelSize:surface.fonts.body
        wrapMode:Text.Wrap; Layout.fillWidth:true; Layout.minimumWidth:0
      }
      Ui.TextField {
        id: search
        visible: surface.renderDialogKind === "picker"
        Layout.fillWidth: true
        foreground: surface.popupColors.text
        placeholderText: "Find by title or app…"
        text: surface.renderDialogQuery
        onTextEdited: surface.stash.dialogQuery = text
        Keys.onDownPressed: picker.incrementCurrentIndex()
        Keys.onUpPressed: picker.decrementCurrentIndex()
        onAccepted: if (picker.currentIndex >= 0 && picker.currentIndex < picker.count)
          surface.stash.restoreWindow(picker.model[picker.currentIndex].id, "")
      }
      ListView {
        id: picker
        visible: surface.renderDialogKind === "picker"
        Layout.fillWidth: true
        Layout.fillHeight:true; Layout.minimumHeight:0
        Layout.preferredHeight: Math.min(Style.space(360), contentHeight, dialog.bodyHeight)
        clip: true; spacing: surface.metrics.labelGap; currentIndex: 0
        model: surface.renderDialogWindows.filter(function(w) {
          return (w.title + " " + w.app).toLowerCase().indexOf(surface.renderDialogQuery.toLowerCase()) >= 0
            && (!surface.dialogOpen || surface.stash.snapshot.windows.some(function(live) { return live.id === w.id }))
        })
        delegate: StashWindowRow {
          id:savedWindowRow
          animations:surface.animations; animationSpeed:surface.animationSpeed
          required property var modelData
          required property int index
          width: picker.width
          height: implicitHeight
          windowData: modelData
          previewEnabled:surface.previewsEnabled
          onHovered:function(value) { windowPreview.request({key:"window:"+modelData.id,app:modelData.app,title:modelData.title,windows:[modelData]},savedWindowRow,value,"picker",surface.itemRect(dialog)) }
          onPointerPressed:windowPreview.dismiss(true)
          hasCursor: ListView.isCurrentItem
          onPointed: picker.currentIndex = index
          onActivated: surface.stash.restoreWindow(modelData.id, "")
          onContextRequested:function(x,y) { surface.stash.openContext({key:"window:"+modelData.id,app:modelData.app,title:modelData.title,windows:[modelData]},surface.screen.name,savedWindowRow.mapToItem(surface.contentItem,x,y)) }
        }
        Controls.ScrollBar.vertical: Controls.ScrollBar {
          id: pickerScrollbar
          contentItem: Rectangle {
            implicitWidth: surface.metrics.sm
            radius: Style.cornerRadius
            color: Style.hoverStateColor(surface.popupColors.text, Commons.Color.accent)
            opacity: pickerScrollbar.active ? 0.6 : 0
          }
          background: Item {}
        }
      }
      Text {
        visible: picker.visible && picker.count === 0
        text: "No stashed windows"
        color: Qt.darker(surface.popupColors.text, 1.4)
        font.family: surface.fonts.family
        font.pixelSize: surface.fonts.body
      }
      DialogHeading {
        id:settingsHeading
        visible:dialog.settingsMode
        title:surface.stash.resetConfirmation ? (surface.stash.resetPositionsOnly ? "Reset positions?" : "Reset settings?") : "Window Stash settings"
      }
      Ui.PanelSeparator { visible:dialog.settingsMode; Layout.fillWidth:true; foreground:surface.popupColors.text }
      SettingDropdown {
        id:settingsSectionMenu
        visible:dialog.settingsMode && dialog.compactNavigation && !surface.stash.resetConfirmation
        Layout.fillWidth:true; Layout.minimumWidth:0
        showLabel:false; label:"Settings section"
        Accessible.name:"Settings section"
        value:surface.settingsSection
        options:surface.settingsSections
        onChanged:function(section) {surface.selectSettingsSection(section)}
        Connections {
          target:surface
          function onSettingsSectionChanged() {settingsSectionMenu.value=surface.settingsSection}
        }
      }
      RowLayout {
        visible:dialog.settingsMode
        Layout.fillWidth:true; Layout.fillHeight:true
        Layout.minimumWidth:0; Layout.minimumHeight:0
        spacing:surface.metrics.popupPadding
        ColumnLayout {
          id:sectionRail
          visible:!dialog.compactNavigation && !surface.stash.resetConfirmation
          Layout.preferredWidth:Style.space(138); Layout.maximumWidth:Style.space(138)
          Layout.fillWidth:false; Layout.alignment:Qt.AlignTop
          spacing:surface.metrics.xxs
          function selectAt(index) {
            var button=sectionButtons.itemAt(Math.max(0,Math.min(index,sectionButtons.count-1)))
            if (button) {
              surface.selectSettingsSection(button.modelData.value)
              button.forceActiveFocus(Qt.TabFocusReason)
            }
          }
          Repeater {
            id:sectionButtons
            model:surface.settingsSections
            delegate:Ui.Button {
              required property var modelData
              Layout.fillWidth:true
              required property int index
              text:modelData.label; leftAlign:true; focusable:true
              activeFocusOnTab:selected || activeFocus
              Keys.onPressed:function(event) {
                switch (event.key) {
                  case Qt.Key_Up: sectionRail.selectAt(index-1); break
                  case Qt.Key_Down: sectionRail.selectAt(index+1); break
                  case Qt.Key_Home: sectionRail.selectAt(0); break
                  case Qt.Key_End: sectionRail.selectAt(sectionButtons.count-1); break
                  default: return
                }
                event.accepted=true
              }
              selected:surface.settingsSection===modelData.value
              Accessible.role:Accessible.PageTab
              Accessible.name:text
              Accessible.selected:selected
              onClicked:surface.selectSettingsSection(modelData.value)
            }
          }
        }
        Rectangle {
          visible:sectionRail.visible
          Layout.preferredWidth:surface.metrics.hairline; Layout.fillHeight:true
          color:surface.popupColors.border
        }
        Flickable {
          id:settingsViewport
          Layout.preferredWidth:Style.space(510)
          visible:dialog.settingsMode
          Layout.fillWidth:true; Layout.fillHeight:true
          Layout.minimumWidth:0; Layout.minimumHeight:0
          Layout.preferredHeight:Math.min(contentHeight,dialog.bodyHeight)
          contentWidth:width; contentHeight:settingsBody.implicitHeight
          boundsBehavior:Flickable.StopAtBounds
          flickableDirection:Flickable.VerticalFlick
          interactive:!iconOpacityRow.slider.dragging && !dockOpacityRow.slider.dragging
          clip:true
          onHeightChanged:settingsFocusDelay.restart()
          onContentYChanged:if (!surface.stash.resetConfirmation && !surface.settingsScrollRestoring)
            surface.settingsFormContentY=contentY
          ColumnLayout {
            id:settingsBody
            width:Math.max(0,settingsViewport.width-surface.metrics.sm*2)
            height:implicitHeight
            spacing:surface.metrics.rowGap
            Text {
              id:settingsErrorText
              visible:surface.stash.lastError!==""
              text:surface.stash.lastError
              textFormat:Text.PlainText
              color:Commons.Color.urgent
              font.family:surface.fonts.family; font.pixelSize:surface.fonts.body
              wrapMode:Text.Wrap; Layout.fillWidth:true; Layout.minimumWidth:0
            }
            ColumnLayout {
              id:bridgeUpdatePane
              visible:!surface.stash.resetConfirmation && surface.stash.bridgeSupportVisible
              Layout.fillWidth:true;Layout.minimumWidth:0
              spacing:surface.metrics.rowGap
              Text {
                id:bridgeStatusText
                text:surface.stash.bridgeSupportText
                textFormat:Text.PlainText
                color:surface.stash.bridgeSupportError ? Commons.Color.urgent : surface.popupColors.text
                font.family:surface.fonts.family;font.pixelSize:surface.fonts.body
                wrapMode:Text.Wrap;Layout.fillWidth:true;Layout.minimumWidth:0
              }
              GridLayout {
                id:bridgeUpdateActions
                Layout.fillWidth:true;Layout.minimumWidth:0
                columns:width<bridgeReloadButton.implicitWidth+bridgeLaterButton.implicitWidth+surface.metrics.sm ? 1 : 2
                columnSpacing:surface.metrics.sm;rowSpacing:surface.metrics.sm
                StashButton {
                  id:bridgeReloadButton
                  visible:!surface.stash.bridgeReloadBlocked
                  text:surface.stash.bridgeReloadBusy ? "Reloading…" : "Reload preview support"
                  tooltipText:"Reload preview support without closing applications"
                  enabled:!surface.stash.settingsBusy && surface.stash.lifecycleReady
                  focusable:true;Layout.minimumWidth:0;Layout.fillWidth:bridgeUpdateActions.columns===1
                  Layout.maximumWidth:bridgeUpdateActions.width
                  animations:surface.animations;animationSpeed:surface.animationSpeed
                  foreground:surface.popupColors.text
                  onClicked:surface.stash.reloadPreviewSupport()
                }
                StashButton {
                  id:bridgeLaterButton
                  text:"Later";focusable:true
                  visible:surface.stash.bridgeUpdateRequired && !surface.stash.bridgeUpdateDeferred && !surface.stash.bridgeReloadBusy
                  Layout.minimumWidth:0;Layout.fillWidth:bridgeUpdateActions.columns===1
                  animations:surface.animations;animationSpeed:surface.animationSpeed
                  foreground:surface.popupColors.text
                  onClicked:surface.stash.deferBridgeUpdate()
                }
              }
              Ui.PanelSeparator {Layout.fillWidth:true;Layout.minimumWidth:0;foreground:surface.popupColors.text}
            }
            ColumnLayout {
              id:settingsContents
              visible:!surface.stash.resetConfirmation
              enabled:!surface.stash.settingsBusy
              Layout.fillWidth:true; Layout.minimumWidth:0
              spacing:surface.metrics.panelGap
              Text {
                visible:!dialog.compactNavigation
                text:settingsSectionMenu.currentLabel()
                textFormat:Text.PlainText
                color:surface.popupColors.text; font.family:surface.fonts.family
                font.pixelSize:surface.fonts.subtitle; font.bold:true
                Layout.fillWidth:true
              }
              SettingsPage {
                section:"general"
                ChoiceRows { id:generalRows; model:SettingsPages.groups.generalRows }
                Ui.PanelSeparator { Layout.fillWidth:true; foreground:surface.popupColors.text }
                GridLayout {
                  Layout.minimumWidth:0
                  columns:settingsBody.width<allStashed.implicitWidth+resetRequest.implicitWidth+positionRequest.implicitWidth+2*surface.metrics.sm ? 1 : 3
                  rowSpacing:surface.metrics.sm; columnSpacing:surface.metrics.sm
                  Layout.alignment:Qt.AlignLeft
                  StashButton {
                    id:allStashed
                    text:"All stashed windows"; focusable:true; bordered:true
                    Layout.maximumWidth:settingsBody.width
                    foreground:surface.popupColors.text
                    animations:surface.animations; animationSpeed:surface.animationSpeed
                    onClicked:surface.stash.allWindows(surface.screen.name)
                  }
                  StashButton {
                    id:positionRequest
                    enabled:resetRequest.enabled
                    text:"Reset positions";focusable:true;bordered:true
                    Layout.maximumWidth:settingsBody.width
                    foreground:surface.popupColors.text
                    animations:surface.animations;animationSpeed:surface.animationSpeed
                    onClicked:surface.stash.askResetSettings(true)
                  }
                  StashButton {
                    id:resetRequest
                    enabled:!surface.stash.settingsBusy && surface.stash.deferredSettings.length===0
                    text:"Reset to defaults"; focusable:true; bordered:true
                    Layout.maximumWidth:settingsBody.width
                    foreground:surface.popupColors.text
                    animations:surface.animations; animationSpeed:surface.animationSpeed
                    onClicked:surface.stash.askResetSettings()
                  }
                }
              }
              SettingsPage {
                section:"layout"
                ChoiceRows { id:placementRows; model:SettingsPages.groups.placementRows }
                GroupHeading { text:"Preview size"; visible:surface.previewMode }
                ChoiceRows { id:sizingRows; model:SettingsPages.groups.sizingRows }
              }
              SettingsPage {
                section:"appearance"
                GroupHeading { text:"Window frame"; visible:surface.previewMode }
                ChoiceRows { id:previewChromeRows; model:SettingsPages.groups.previewChromeRows }
                GroupHeading { text:"Folded icons"; visible:surface.previewMode }
                ChoiceRows { id:iconRows; model:SettingsPages.groups.iconRows }
                SettingOpacity { id:iconOpacityRow; modelData:({key:"iconOpacity", label:surface.previewMode ? "Preview and icon opacity" : "Icon opacity", section:"appearance"}) }
                GroupHeading { text:"Dock"; visible:surface.floatingMode || surface.config.presentation==="dock" }
                ChoiceRows { id:dockRows; model:SettingsPages.groups.dockRows }
                SettingNumber { id:radiusRow; modelData:({key:"dockCornerRadius", label:"Corner radius (px)", maximum:64, defaultValue:12, section:"appearance"}) }
                SettingOpacity { id:dockOpacityRow; modelData:({key:"dockOpacity", label:"Dock opacity", section:"appearance"}) }
                GroupHeading { text:"Motion" }
                ChoiceRows { id:motionRows; model:SettingsPages.groups.motionRows }
              }
              SettingsPage {
                section:"previews"
                ChoiceRows { id:floatingUpdateRows; model:SettingsPages.groups.floatingUpdateRows }
                ChoiceRows { id:previewRows; model:SettingsPages.groups.previewRows }
                Repeater {
                  id:previewTimingRows
                  model:[
                    {key: "previewDelay", label: "Preview delay (ms)", maximum: 1500, defaultValue: 400, stepSize: 50, section: "previews"},
                    {key: "previewHideDelay", label: "Preview hide delay (ms)", maximum: 1000, defaultValue: 200, stepSize: 50, section: "previews"}
                  ]
                  delegate:SettingNumber {}
                }
                ChoiceRows { id:renderingRows; model:SettingsPages.groups.renderingRows }
                Text {
                  visible:surface.livePreviewsEnabled && (surface.stash.adaptivePreviews || surface.config.livePreviewCompatibility==="enhanced") && text!==""
                  text:surface.stash.previewCompatibilityError || ""
                  textFormat:Text.PlainText
                  color:Commons.Color.urgent; font.family:surface.fonts.family; font.pixelSize:surface.fonts.caption
                  wrapMode:Text.Wrap; Layout.fillWidth:true; Layout.minimumWidth:0
                }
              }
              SettingsPage {
                section:"interaction"
                ChoiceRows { id:interactionRows; model:SettingsPages.groups.interactionRows }
                Text {
                  visible:surface.config.floatingPreviewInteraction!=="off" && text!==""
                  text:(surface.config.floatingPreviewInteraction==="always" ? surface.stash.previewSceneError : surface.stash.previewInteractionError) || ""
                  textFormat:Text.PlainText
                  color:Commons.Color.urgent; font.family:surface.fonts.family; font.pixelSize:surface.fonts.caption
                  wrapMode:Text.Wrap; Layout.fillWidth:true; Layout.minimumWidth:0
                }
              }
              SettingsPage {
                section:"shortcuts"
                Repeater {
                  id:shortcutRows
                  model:[{key:"minimizeShortcut",label:"Minimize window"},
                    {key:"restoreLastShortcut",label:"Restore newest"},
                    {key:"restoreOldestShortcut",label:"Restore oldest"},
                    {key:"searchShortcut",label:"Search stashed windows"}]
                  delegate:StashShortcutField {
                    required property var modelData
                    readonly property string canonicalDefault:(surface.stash.snapshot.shortcutDefaults || {})[modelData.key] || ""
                    enabled:!!surface.stash.snapshot.shortcutDefaults
                    openHelpKey:surface.settingsHelpKey
                    onHelpToggled:key=>surface.settingsHelpKey=key
                    stash:surface.stash; settingKey:modelData.key; label:modelData.label
                    binding:surface.config[modelData.key]===undefined ? canonicalDefault : surface.config[modelData.key]
                    defaultBinding:canonicalDefault
                    animations:surface.animations; animationSpeed:surface.animationSpeed; foreground:surface.popupColors.text
                  }
                }
                StashShortcutField {
                  id:interactionExitRow
                  readonly property string canonicalDefault:(surface.stash.snapshot.shortcutDefaults || {}).floatingPreviewExitShortcut || ""
                  visible:surface.previewMode && surface.config.floatingPreviewInteraction!=="off"
                  enabled:!!surface.stash.snapshot.shortcutDefaults
                  openHelpKey:surface.settingsHelpKey
                  onHelpToggled:key=>surface.settingsHelpKey=key
                  stash:surface.stash; settingKey:"floatingPreviewExitShortcut"
                  label:surface.config.floatingPreviewInteraction==="always" ? "Release preview focus" : "Stop interacting"
                  binding:surface.config.floatingPreviewExitShortcut===undefined ? canonicalDefault : surface.config.floatingPreviewExitShortcut
                  defaultBinding:canonicalDefault
                  animations:surface.animations;animationSpeed:surface.animationSpeed;foreground:surface.popupColors.text
                }
              }
            }
            ColumnLayout {
              id:resetPane
              visible:surface.stash.resetConfirmation
              Layout.fillWidth:true; Layout.minimumWidth:0
              spacing:surface.metrics.rowGap
              Text {
                Layout.fillWidth:true; Layout.minimumWidth:0
                text:surface.stash.resetPositionsOnly
                  ? "Reset dock, icon and preview positions on all monitors? Your windows, preview sizes, proportions and settings will be kept."
                  : "Reset all Window Stash settings to their defaults, including keyboard shortcuts? Stashed windows and saved positions will be kept."
                textFormat:Text.PlainText
                wrapMode:Text.Wrap
                color:surface.popupColors.text
                font.family:surface.fonts.family; font.pixelSize:surface.fonts.body
              }
              GridLayout {
                id:resetActions
                Layout.fillWidth:true; Layout.minimumWidth:0
                columns:width<resetCancel.implicitWidth+resetConfirm.implicitWidth+surface.metrics.sm ? 1 : 3
                columnSpacing:surface.metrics.sm; rowSpacing:surface.metrics.sm
                Item { visible:resetActions.columns===3; Layout.fillWidth:true }
                StashButton {
                  id:resetCancel
                  text:"Cancel"; focusable:true
                  Layout.minimumWidth:0; Layout.fillWidth:resetActions.columns===1
                  enabled:!surface.stash.resetBusy
                  animations:surface.animations; animationSpeed:surface.animationSpeed
                  foreground:surface.popupColors.text
                  onClicked:surface.stash.cancelResetSettings()
                }
                StashButton {
                  id:resetConfirm
                  text:settingsBody.width<Style.space(220) ? "Reset" : tooltipText
                  tooltipText:surface.stash.resetPositionsOnly ? "Reset positions" : "Reset to defaults";focusable:true
                  Layout.minimumWidth:0; Layout.fillWidth:resetActions.columns===1
                  enabled:!surface.stash.settingsBusy
                  animations:surface.animations; animationSpeed:surface.animationSpeed
                  foreground:surface.popupColors.text
                  onClicked:surface.stash.resetSettings()
                }
              }
            }
            Item { Layout.fillWidth:true; Layout.preferredHeight:surface.metrics.xxs }
          }
          Controls.ScrollBar.vertical:Controls.ScrollBar {
            id:settingsScrollbar
            policy:Controls.ScrollBar.AsNeeded
            interactive:true
            minimumSize:Math.min(1,Style.space(24)/Math.max(1,height))
            contentItem:Rectangle { implicitWidth:surface.metrics.sm; radius:Style.cornerRadius
              color:Style.hoverStateColor(surface.popupColors.text,Commons.Color.accent); opacity:settingsScrollbar.active ? .6 : 0 }
            background:Item {}
          }
        }
      }
    }
  }
  StashPreview {
    id:windowPreview
    stash:surface.stash
    config:surface.config
    area:surface.usableArea
    coordinateRoot:surface.contentItem
    screenName:surface.screen.name
    blocked:surface.previewMode || !surface.stash.captureAllowedFor(surface.screen.name)
      || surface.stash.contextOpen || (surface.stash.dialogKind!=="" && surface.stash.dialogKind!=="picker")
      || surface.bubbleHeld || floatingDock.held || floatingPreviews.held
    onInputChanged:surface.refreshInputMask()
    onRestoring:floatingDock.close("restore")
  }
  StashContextMenu {
    id:contextMenu
    stash:surface.stash
    host:surface
    screenName:surface.screen.name
    area:surface.usableArea
    animations:surface.animations; animationSpeed:surface.animationSpeed
    onInputChanged:surface.refreshInputMask()
  }
  Component.onCompleted: {
    sizingReady=true;updateSizes()
    var next = stash.surfaces.slice(); next.push(surface); stash.surfaces = next
    modelDelay.restart()
  }
  Component.onDestruction: if (stash) stash.surfaces = stash.surfaces.filter(function(s) { return s !== surface })
}
