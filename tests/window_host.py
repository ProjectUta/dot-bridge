"""A stand-in for pywebview that keeps its threading: every window belongs to one UI thread, which also runs the
handlers of a window that the user closes. With blocking=True hiding, showing and closing wait for that thread, as on
Windows; otherwise they are queued, as on macOS. A caller that holds a lock the UI thread needs then shows as a hang."""
from inspect import signature
from queue import Queue
from threading import Event, Thread, current_thread
from types import SimpleNamespace


class _Event(list):
    def __init__(self):
        super().__init__()
        self.happened = Event()

    def __iadd__(self, handler):
        self.append(handler)
        return self

    def is_set(self):
        return self.happened.is_set()


class Window:
    def __init__(self, host, title, url, **options):
        self.host, self.title, self.url = host, title, url
        self.visible, self.gone = not options.get("hidden"), False
        self.scripts, self.functions = [], {}
        self.events = SimpleNamespace(closing=_Event(), loaded=_Event(), resized=_Event(), before_show=_Event())
        self.native = SimpleNamespace(WindowState="Normal", Activate=lambda: None, BeginInvoke=host.post)

    def expose(self, *functions):
        self.functions.update({function.__name__: function for function in functions})

    def call(self, name, *args):
        """The page calls the backend, in a thread of its own as pywebview does. Returns the thread and its answer."""
        answer = []
        caller = Thread(target=lambda: answer.append(self.functions[name](*args)), daemon=True)
        caller.start()
        return caller, answer

    def _set(self, visible):
        if not self.gone:
            self.visible = visible

    def show(self):
        self.host.invoke(lambda: self._set(True))

    def hide(self):
        self.host.invoke(lambda: self._set(False))

    def restore(self):
        self.host.invoke(lambda: setattr(self.native, "WindowState", "Normal"))

    def set_title(self, title):
        self.title = title

    def run_js(self, script):
        self.scripts.append(script)

    def evaluate_js(self, script, callback=None):
        self.scripts.append(script)
        if callback:
            Thread(target=callback, args=(True,), daemon=True).start()
        return True

    def destroy(self):
        """WinForms asks the handlers here, too; NSWindow's close does not."""
        self.host.invoke(self._close if self.host.blocking else self.go)

    def user_closes(self):
        """Alt+F4, the taskbar, Cmd+W: the UI thread asks the handlers whether the window may go."""
        self.host.post(self._close)

    def _close(self):
        if not self.gone and not any([handler() is False for handler in self.events.closing]):
            self.go()

    def go(self):
        self.visible, self.gone = False, True
        if all(window.gone for window in self.host.windows):
            self.host.post(None)


class Host:
    def __init__(self, blocking=False):
        self.blocking = blocking
        self.screens, self.windows = [], []
        self.ready, self.ended = Event(), Event()
        self._tasks, self._ui = Queue(), None

    def create_window(self, title, url, **options):
        self.windows.append(Window(self, title, url, **options))
        return self.windows[-1]

    def post(self, task):
        self._tasks.put((task, None))

    def invoke(self, task):
        if current_thread() is self._ui:
            task()
            return
        done = Event()
        self._tasks.put((task, done))
        if self.blocking and not done.wait(20) and not self.ended.is_set():
            raise AssertionError("the UI thread does not answer")

    def start(self, worker, **options):
        self._ui = current_thread()
        for window in self.windows:
            window.events.loaded.happened.set()
            for handler in window.events.loaded:
                Thread(target=handler, args=(window,) if signature(handler).parameters else (), daemon=True).start()
        Thread(target=worker, daemon=True).start()
        self.ready.set()
        try:
            while True:
                task, done = self._tasks.get(timeout=60)
                if task is None:
                    return
                task()
                if done:
                    done.set()
        finally:
            self.ended.set()
