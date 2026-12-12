"""Run the bridge's frame scheduler against a deterministic clock and render event."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from test_fullscreen_native_memory import production_function


PRELUDE = r'''
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cmath>
#include <functional>
#include <memory>
#include <optional>
using namespace std::chrono_literals;
struct Clock : std::chrono::steady_clock {
    static inline time_point time{};
    static time_point now() { return time; }
};
struct Timer {
    std::optional<Clock::duration> delay;
    bool armed() const { return delay.has_value(); }
    void updateTimeout(std::optional<Clock::duration> d) { delay = d; }
};
auto interactionTimer = std::make_shared<Timer>();
Clock::time_point interactionDeadline;
Clock::duration interactionInterval;
struct Vector2D { double x, y; };
struct Monitor {
    float m_refreshRate;
    int requests = 0;
    bool m_dpmsStatus = true;
    Vector2D m_transformedSize{1920,1080};
    void scheduleFrame(int = 0) { ++requests; }
};
using PHLMONITOR = std::shared_ptr<Monitor>;
bool operator==(const std::weak_ptr<Monitor>& a, const PHLMONITOR& b) { return a.lock() == b; }
struct Window { std::weak_ptr<Monitor> m_monitor; bool parked = true, tagged = true; };
using PHLWINDOW = std::shared_ptr<Window>;
bool privateWindow(const PHLWINDOW& window) { return window && window->parked; }
bool stashTagged(const PHLWINDOW& window) { return window->tagged; }
namespace Time { using steady_tp = Clock::time_point; }
constexpr auto FRAME_TIME = 66666666ns;
namespace State {
    struct Active { bool contains(PHLMONITOR m) { return m->m_dpmsStatus; } };
    auto monitorState() { static Active a; return &a; }
}
namespace Aquamarine { struct IOutput { enum { AQ_SCHEDULE_NEEDS_FRAME }; }; }
namespace Screenshare {
    struct Manager {
        int pendingWindowFrames = 0;
        Manager& outputCopyFBState(PHLMONITOR) { return *this; }
    };
    auto mgr() { static Manager m; return &m; }
}
using Listener = std::function<void(PHLMONITOR)>;
struct Render {
    struct IHyprRenderer {};
    struct CRenderContext {
        bool m_renderingSnapshot = false, m_blockSurfaceFeedback = false;
        struct { Vector2D fbSize{1920,1080}; bool noSimplify = false; } m_data;
    };
    struct SWindowRenderPresentation { bool workspaceScene = false; };
    using eRenderPassMode = int;
    std::shared_ptr<Listener> listen(Listener fn) { return std::make_shared<Listener>(fn); }
};
bool popupsSupported = true;
bool sameWindow(const auto& identity, Window* window, bool) { return identity.window.lock().get() == window; }
bool snapshot, scene;
void draw(Render::IHyprRenderer*, Render::CRenderContext& context, PHLWINDOW, PHLMONITOR,
          const Render::SWindowRenderPresentation& presentation, const Time::steady_tp&, bool, int, bool, bool) {
    snapshot = context.m_renderingSnapshot;
    scene = presentation.workspaceScene;
}
struct Hook { decltype(&draw) m_original = draw; } hook, *renderWindowHook = &hook;
namespace Event {
    struct Bus { struct { struct { Render preChecks; } render; } m_events; };
    auto bus() { static Bus b; return &b; }
}
'''
STATE = r'''
struct Interaction {
    FrameRate fps = FrameRate::Monitor;
    std::weak_ptr<Monitor> monitor;
    std::shared_ptr<Listener> outputFrame;
    Clock::time_point lastOutputFrame, lastCapture, lastSynthetic;
    struct { std::weak_ptr<Window> window; } identity;
};
std::optional<Interaction> interaction;
bool valid = true;
bool validateInteraction() { return valid; }
bool sourceCapturePending(std::shared_ptr<Window>, PHLMONITOR output) {
    return Screenshare::mgr()->outputCopyFBState(output).pendingWindowFrames > 0;
}
int frames = 0;
void presentWindow(std::shared_ptr<Window>, PHLMONITOR) { ++frames; }
'''
CHECK = r'''
int main() {
    auto fast = std::make_shared<Monitor>(240.0f), slow = std::make_shared<Monitor>(59.94f);
    interaction.emplace();
    auto window = std::make_shared<Window>();
    window->m_monitor = fast;
    interaction->identity.window = window;
    interaction->monitor = fast;
    scheduleInteractionFrames();
    assert(interactionTimer->delay == 4166667ns);
    // Late dispatch consumes slack on the next deadline, without cumulative drift.
    interactionTimer->delay.reset();
    Clock::time += 4200us;
    scheduleInteractionFrames();
    assert(interactionDeadline.time_since_epoch() == 8333334ns);
    interactionTimer->delay.reset();
    Clock::time += 40ms;
    scheduleInteractionFrames();
    assert(interactionTimer->delay == 4166667ns);
    interaction->monitor = slow;
    scheduleInteractionFrames();
    assert(interactionTimer->delay > 16683us && interactionTimer->delay < 16684us);
    slow->m_refreshRate = 144;
    scheduleInteractionFrames();
    assert(interactionTimer->delay == 6944444ns);
    // A real capture on the selected output takes precedence over a competing
    // synthetic callback, with a timed fallback if capture stalls.
    window->m_monitor = slow;
    Render::CRenderContext context;
    auto render = [&](PHLWINDOW source, bool standalone) {
        renderWindow(nullptr, context, source, slow, {}, Clock::time, false, 0, true, standalone);
    };
    // Only the interactive capture includes hidden popups without desktop blur.
    render(window, false);
    assert(!snapshot && !scene);
    render(std::make_shared<Window>(), true);
    assert(!snapshot && !scene);
    render(window, true);
    assert(snapshot && scene && !context.m_renderingSnapshot);
    assert(!context.m_data.noSimplify);
    // Exported pixels beyond either output edge must survive the later pass,
    // including when the preview holds no application input.
    auto other = std::make_shared<Window>();
    for (Vector2D size : {Vector2D{1921,1080}, Vector2D{1920,1081}, Vector2D{2646,1936}}) {
        context.m_data.fbSize = size;
        render(other, false);
        assert(!context.m_data.noSimplify);
        other->parked = false;
        render(other, true);
        assert(!context.m_data.noSimplify);
        other->parked = true;
        other->tagged = false;
        render(other, true);
        assert(!context.m_data.noSimplify);
        other->tagged = true;
        render(other, true);
        assert(context.m_data.noSimplify && !snapshot && !scene);
        context = {};
    }
    assert(interaction->lastCapture == Clock::time);
    interaction->lastSynthetic = Clock::time;
    presentInteraction(slow, interactionInterval);
    assert(frames == 0);
    interactionTimer->delay.reset();
    scheduleInteractionFrames();
    assert(interactionDeadline == Clock::time + 3 * interactionInterval);
    Clock::time = interactionDeadline;
    presentInteraction(slow, interactionInterval);
    assert(frames == 1);
    // Mixed output copies need a source commit only while a copy is pending.
    window->m_monitor = fast;
    presentInteraction(slow, interactionInterval);
    assert(fast->requests == 0);
    Screenshare::mgr()->pendingWindowFrames = 1;
    presentInteraction(slow, interactionInterval);
    assert(fast->requests == 1);
    fast->m_dpmsStatus = false;
    presentInteraction(slow, interactionInterval);
    assert(fast->requests == 1);
    interaction->lastCapture = {};
    frames = 0;
    interaction->fps = FrameRate::Fps30;
    scheduleInteractionFrames();
    assert(interactionTimer->delay == 33333333ns);
    interaction->fps = FrameRate::Fps60;
    scheduleInteractionFrames();
    assert(interactionTimer->delay == 16666667ns);
    interaction->fps = FrameRate::Uncapped;
    scheduleInteractionFrames();
    assert(!interactionTimer->armed() && slow->requests == 1);
    (*interaction->outputFrame)(fast);
    assert(frames == 0);
    (*interaction->outputFrame)(slow);
    assert(frames == 1);
    valid = false;
    (*interaction->outputFrame)(slow);
    assert(frames == 1);
    interaction->fps = FrameRate::Monitor;
    scheduleInteractionFrames();
    assert(!interaction->outputFrame && interactionTimer->armed());
    interaction.reset();
    scheduleInteractionFrames();
    assert(!interactionTimer->armed());
}
'''


@unittest.skipUnless(shutil.which('c++'), 'Frame pacing test requires a C++ compiler')
class FramePacingTests(unittest.TestCase):
    def test_deadlines_render_events_and_release(self):
        src = Path(__file__).resolve().parents[1] / 'native/preview.cpp'
        rates = re.search(r'^enum class FrameRate \{[^}]+\};', src.read_text(), re.M)[0]
        functions = (('bool', 'oversizedCapture'), ('void', 'renderWindow'), ('Clock::duration', 'framePeriod'), ('Clock::time_point', 'captureDeadline'),
                     ('void', 'presentInteraction'), ('void', 'scheduleInteractionFrames'))
        scheduler = ''.join(production_function(result, name) for result, name in functions)
        with tempfile.TemporaryDirectory(prefix='stash-pacing-') as tmp:
            binary = Path(tmp) / 'test'
            subprocess.run(['c++', '-std=c++20', '-x', 'c++', '-', '-o', str(binary)], check=True,
                           input=PRELUDE + rates + STATE + scheduler + CHECK, text=True, timeout=30)
            subprocess.run([binary], check=True, timeout=5)
