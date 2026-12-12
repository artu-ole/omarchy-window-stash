pragma ComponentBehavior: Bound
import QtQuick
import Quickshell.Hyprland
import Quickshell.Io

Item {
  id:lookup
  property int generation:0
  property bool pending:false
  property bool inFlight:false
  property bool outputReady:false
  property var exitCode:null
  signal completed(int batch,var clients)

  // Requests arriving after launch need a newer snapshot, even for the same address.
  function request() {
    pending=true
    Qt.callLater(start)
    return generation+1
  }
  function start() {
    if (!pending || inFlight) return
    pending=false; inFlight=true; generation++
    outputReady=false; exitCode=null
    Hyprland.refreshToplevels()
    process.running=true
    deadline.restart()
  }
  function finish() {
    if (!inFlight || !outputReady || exitCode===null) return
    deadline.stop()
    var clients=null
    if (exitCode===0) {
      try { clients=JSON.parse(output.text) } catch (error) {}
    }
    completed(generation,clients)
    inFlight=false
    if (pending) Qt.callLater(start)
  }
  Timer {
    id:deadline; interval:1000
    onTriggered:{
      if (process.running) process.signal(9)
      else { lookup.outputReady=true; lookup.exitCode=-1; lookup.finish() }
    }
  }
  Process {
    id:process
    command:["hyprctl","-j","clients"]
    stdout:StdioCollector {
      id:output
      onStreamFinished: { lookup.outputReady=true; lookup.finish() }
    }
    onExited:function(code) { lookup.exitCode=code; lookup.finish() }
  }
}
