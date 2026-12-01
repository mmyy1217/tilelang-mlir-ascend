"""Worker-host phase events. Only the terminal receipt attests the final log."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import os
import re
import tempfile
import threading
import time


_active_case = ContextVar('active_case', default={})
_recorder = ContextVar('phase_recorder', default=None)


class Recorder:
    def __init__(self, context, live_path):
        self.identity = {k: context.get(k) for k in ('project_id', 'run_id', 'request_id')}
        self.live_path = live_path
        self.active = {}
        self.sequence = 0
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.changed = threading.Event()

    def publish(self):
        """Publish a preview outside the worker execution thread."""
        if self.live_path is None:
            return
        with self.lock:
            now = time.perf_counter_ns()
            rows = [dict(row, elapsed_s=(now - began) / 1e9) for row, began in self.active.values()]
        tmp = None
        try:
            self.live_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.live_path.parent, delete=False) as stream:
                tmp = stream.name
                stream.write(json.dumps(dict(self.identity, schema='operator-harness/live-phases@1',
                                             phases=rows)).encode())
            os.replace(tmp, self.live_path)
        except OSError:
            pass
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def heartbeat(self):
        while True:
            self.changed.wait(3)
            self.changed.clear()
            if self.stopped.is_set():
                return
            self.publish()

    def start(self, phase, context):
        with self.lock:
            self.sequence += 1
            row = dict(self.identity, span_id=self.sequence, phase=phase, case_id=context.get('case_id'),
                       started_at=datetime.now(timezone.utc).isoformat())
            self.active[self.sequence] = (row, time.perf_counter_ns())
            print('HARNESS_PHASE_START_V1 ' + json.dumps(row), flush=True)
            self.changed.set()
            return self.sequence

    def finish(self, span_id, status):
        with self.lock:
            row, began = self.active.pop(span_id)
            print('HARNESS_PHASE_V1 ' + json.dumps(dict(row, status=status,
                  ended_at=datetime.now(timezone.utc).isoformat(),
                  duration_s=(time.perf_counter_ns() - began) / 1e9)), flush=True)
            self.changed.set()


@contextmanager
def phase(name, context):
    recorder = _recorder.get()
    if recorder is None:
        yield
        return
    token = _active_case.set(context)
    span = recorder.start(name, context)
    try:
        yield
    except BaseException:
        recorder.finish(span, 'interrupted')
        raise
    else:
        recorder.finish(span, 'completed')
    finally:
        _active_case.reset(token)


class CompileObserver(logging.Handler):
    def __init__(self, context, recorder):
        super().__init__()
        self.context = context
        self.recorder = recorder
        self.pending = {}
        self.observed_start = False

    def emit(self, record):
        match = re.match(r'TileLang (begins|completes) to compile kernel `([^`]+)`', record.getMessage())
        if not match:
            return
        key = record.thread, match[2]
        if match[1] == 'begins':
            self.observed_start = True
            span = self.recorder.start('compile', _active_case.get() or self.context)
            self.pending.setdefault(key, []).append(span)
        elif self.pending.get(key):
            self.recorder.finish(self.pending[key].pop(), 'completed')


@contextmanager
def observe_compiler(context, live_path=None):
    if not context.get('tracing_enabled'):
        yield
        return
    recorder = Recorder(context, live_path)
    token = _recorder.set(recorder)
    logger = logging.getLogger('tilelang.jit.kernel')
    observer = CompileObserver(context, recorder)
    logger.addHandler(observer)
    pulse = threading.Thread(target=recorder.heartbeat, name='worker-phase-preview', daemon=True)
    pulse.start()
    try:
        yield
    finally:
        logger.removeHandler(observer)
        if not observer.observed_start:
            reason = 'no_jit_boundary' if logger.isEnabledFor(logging.INFO) else 'info_disabled'
            print('HARNESS_COMPILE_OBSERVATION_V1 ' + json.dumps(dict(recorder.identity, reason=reason)), flush=True)
        recorder.stopped.set()
        recorder.changed.set()
        pulse.join()
        _recorder.reset(token)
        if live_path is not None:
            try:
                live_path.unlink(missing_ok=True)
            except OSError:
                pass
