"""Identity-checked Control processes, separated into accounting and cancellation roots."""
import json
import os
from pathlib import Path


def _record(path):
    try:
        if path.stat().st_size>2_000_000:return {}
        value=json.loads(path.read_text())
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}


def registered_roots(control_home,birth_fn):
    """Return (measured, stoppable) roots; stale or malformed identities grant nothing.

    The controller and GUI remain alive to report a resource stop and retain the
    emergency button. Only the observed native helper is cancellation-owned.
    """
    home=Path(control_home)
    state=_record(home/'state.json');client=_record(home/'client.json')
    measured=set();stoppable=set();protected={os.getpid()}
    pairs=((state,'backend_pid','backend_birth',False),
           (state,'ui_pid','ui_birth',False),
           (client,'pid','birth',False),
           (state,'worker_pid','worker_birth',True))
    for record,pid_key,birth_key,may_stop in pairs:
        pid=record.get(pid_key);expected=record.get(birth_key)
        if type(pid) is not int or pid<=1 or type(expected) is not int or expected<=0:continue
        try:actual=birth_fn(pid)
        except (OSError,ValueError,TypeError):continue
        if type(actual) is not int or actual!=expected:continue
        measured.add(pid)
        if may_stop:stoppable.add(pid)
        else:protected.add(pid)
    return measured,stoppable-protected
