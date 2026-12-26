"""Çekirdeği arka plan thread'inde başlatıp durduran motor. Arayüz kullanır; tkinter gerektirmez."""
import asyncio
import threading
import types

import bypass

STOPPED, STARTING, RUNNING, STOPPING = "stopped", "starting", "running", "stopping"


def make_args(full=False, all_sites=False, profile="vodafone", **extra):
    values = dict(port=8080, profile=profile, strategy="auto", delay=0.02, frag_ports={443}, no_system=False,
                  test=False, full=full, restore=False, no_mitm=False, dns_mode="auto", verbose=False,
                  all_sites=all_sites, on_ready=None)
    values.update(extra)
    return types.SimpleNamespace(**values)


def _ignore_cancelled(loop, context):
    if not isinstance(context.get("exception"), asyncio.CancelledError):
        loop.default_exception_handler(context)


class Engine:
    def __init__(self, on_state=lambda state: None):
        self.on_state = on_state          # herhangi bir thread'den çağrılabilir
        self.state = STOPPED
        self.failed = False               # son çalıştırma kendiliğinden bittiyse True
        self._lock = threading.RLock()
        self._thread = self._loop = self._task = None
        self._stop_requested = False

    def _set(self, state):
        with self._lock:
            self.state = state
            self.on_state(state)

    def _ready(self):
        with self._lock:
            if not self._stop_requested:
                self._set(RUNNING)

    def start(self, args):
        with self._lock:
            if self.state != STOPPED:
                return False
            self._stop_requested = self.failed = False
            self._loop = self._task = None
            args.on_ready = self._ready
            self._set(STARTING)
            self._thread = threading.Thread(target=self._run, args=(args,), name="bypass-engine")
            self._thread.start()
            return True

    def _run(self, args):
        async def runner():
            loop = asyncio.get_running_loop()
            loop.set_exception_handler(_ignore_cancelled)
            with self._lock:
                self._loop, self._task = loop, asyncio.current_task()
                if self._stop_requested:
                    return
            await bypass.main(args)
            if not self._stop_requested:
                self.failed = True        # main kendi döndüyse başlatılamamıştır

        try:
            bypass.reset_runtime()
            asyncio.run(runner())
        except (asyncio.CancelledError, SystemExit):
            pass
        except Exception as e:
            self.failed = True
            print(f"[HATA] {type(e).__name__}: {e}")
        finally:
            self._set(STOPPED)

    def stop(self):
        with self._lock:
            if self.state in (STOPPED, STOPPING):
                return
            self._stop_requested = True
            loop, task = self._loop, self._task
            self._set(STOPPING)
        if loop is not None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:          # döngü zaten kapandı
                pass

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)
