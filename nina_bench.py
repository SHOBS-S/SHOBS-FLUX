"""SHOBS-FLUX: the bench ladder (bench.plan_ladder) as a sequence for N.I.N.A.'s Advanced Sequencer (1.4.0, John 26 Dec).

"Load complete sequence from JSON file" opens it. It holds camera instructions, messages and waits only: NOTHING that
moves the mount, the focuser or the rotator. The frames are inside a target container because NINA then writes its name in
their OBJECT keyword (and in the path, when the user's file pattern has $$TARGETNAME$$; NINA's default has not):
bench.scan_folder tells the ladder from other flats by it. Its position (0, 0) is never used.

The format was matched to a sequence NINA 3.2 saved on John's rig (tests/nina_template.json; names changed) and
to NINA's source, branch release/3.2.x (commit 9c1661d, NINA.Sequencer): TakeExposure (ImageType "FLAT" / "BIAS", gain
or offset -1 = the default set in NINA's camera settings), MessageBox (its Cancel stops the sequence), WaitForTimeSpan (seconds), CoolCamera,
WarmCamera. SHOBS-SCHED writes a night's sequence the same way (its nina_sequence.py); each app keeps its own copy, so
each works without the other. Pure functions: no Tk, no files."""
from __future__ import annotations

import json
import math

import bench

WARM_UP_MIN = 30
BIAS_FRAMES = 2 * bench.BIAS_PAIRS
ABORT = 2                    # NINA.Sequencer/Utility/InstructionErrorBehavior.cs: AbortOnError (0 = go on)
_SEQ = "NINA.Sequencer"
_LIST = "System.Collections.ObjectModel.ObservableCollection`1[[{0}, NINA.Sequencer]], System.ObjectModel"
_CONDITIONS = _LIST.format("NINA.Sequencer.Conditions.ISequenceCondition")
_ITEMS = _LIST.format("NINA.Sequencer.SequenceItem.ISequenceItem")
_TRIGGERS = _LIST.format("NINA.Sequencer.Trigger.ISequenceTrigger")
_EXPOSURE_INFO = ("NINA.Core.Utility.AsyncObservableCollection`1[[NINA.Sequencer.Utility.ExposureInfo, "
                  "NINA.Sequencer]], NINA.Core")


class _Ids:
    """NINA's "$id" numbers, in the order the objects are written."""

    def __init__(self):
        self.n = 0

    def new(self) -> str:
        self.n += 1
        return str(self.n)


def _item(kind: str, on_error: int = 0, **fields):
    """An instruction; a field may be a function (ids) -> a nested object, numbered in its place."""
    def make(ids, parent):
        out = {"$id": ids.new(), "$type": f"{_SEQ}.SequenceItem.{kind}, {_SEQ}"}
        for k, v in fields.items():
            out[k] = v(ids) if callable(v) else v
        out.update({"Parent": {"$ref": parent}, "ErrorBehavior": on_error, "Attempts": 1})
        return out
    return make


def _container(kind: str, name: str, items=(), extra=None):
    def make(ids, parent):
        me = ids.new()

        def many(what, makers=()):
            out = {"$id": ids.new(), "$type": what, "$values": []}
            out["$values"] = [m(ids, me) for m in makers]
            return out
        out = {"$id": me, "$type": f"{_SEQ}.Container.{kind}, {_SEQ}"}
        if extra:
            out.update(extra(ids))
        out.update({"Strategy": {"$type": f"{_SEQ}.Container.ExecutionStrategy.SequentialStrategy, {_SEQ}"},
                    "Name": name})
        out["Conditions"] = many(_CONDITIONS)
        out["IsExpanded"] = True
        out["Items"] = many(_ITEMS, items)
        out["Triggers"] = many(_TRIGGERS)
        out["Parent"] = {"$ref": parent} if parent else None
        out.update({"ErrorBehavior": 0, "Attempts": 1})
        return out
    return make


def _whole(x) -> int | None:
    try:
        return int(round(float(x))) if math.isfinite(float(x)) else None
    except (TypeError, ValueError):
        return None


def bench_name(setup: dict) -> str:
    """The target name the frames carry (OBJECT): "ZWO ASI2600MM Pro gain 100 bench" (letters, digits, spaces, . _ - only)."""
    cam = str((setup or {}).get("instrume") or "Camera")
    gain = _whole((setup or {}).get("gain_setting"))
    cam = " ".join("".join(c if (c.isascii() and c.isalnum()) or c in "._-" else " " for c in cam).split())
    # at most 60 characters: NINA cuts a FITS text at 68, and the last word is what bench.scan_folder looks for
    return f"{cam[:40].strip() or 'Camera'}{f' gain {gain}' if gain is not None else ''}{bench.BENCH_WORD}"


def split(plan: dict) -> tuple[list, list]:
    """The ladder's two halves, as the written plan has them (bench.plan_text)."""
    ex = list(plan["exposures"])
    half = (len(ex) + 1) // 2
    return ex[:half], ex[half:]


def frame_counts(plan: dict, bias: bool) -> tuple[int, int]:
    """(flats, bias frames) the sequence takes."""
    return 2 * len(plan["exposures"]) + 6, BIAS_FRAMES if bias else 0


def sequence(plan: dict, setup: dict, bias: bool = False) -> dict:
    """The ladder as NINA's JSON objects. setup: shobs_profile.setup_key of the test flat (or of the run): gain,
    offset, binning and set temperature, the same for every frame. bias: also 40 bias frames, first."""
    s = setup or {}
    gain, offset, temp = _whole(s.get("gain_setting")), _whole(s.get("offset")), s.get("set_temp_c")
    binning = max(1, _whole(s.get("binning")) or 1)
    name = bench_name(s)

    def shot(t, kind):
        return _item("Imaging.TakeExposure", ExposureTime=float(t), Gain=-1 if gain is None else gain,
                     Offset=-1 if offset is None else offset,
                     Binning=lambda ids: {"$id": ids.new(), "$type": "NINA.Core.Model.Equipment.BinningMode, NINA.Core",
                                          "X": binning, "Y": binning},
                     ImageType=kind, ExposureCount=0)

    def pairs(title, exposures):
        return _container("SequentialContainer", title, [shot(t, "FLAT") for t in exposures for _k in range(2)])

    first, second = split(plan)
    ref = [plan["drift"]]
    # a camera that does not get cold stops the run: warm frames would measure nothing
    cool = [_item("Camera.CoolCamera", on_error=ABORT, Temperature=float(temp), Duration=0.0)] if temp is not None else []
    steps = []
    if bias:
        steps += [_item("Utility.MessageBox", Text="SHOBS-FLUX bench, step 1: bias. Panel OFF, scope capped, dark. Then "
                                                   "continue."),
                  *cool, _container("SequentialContainer", "Bias", [shot(0.0, "BIAS")] * BIAS_FRAMES)]
    steps.append(_item("Utility.MessageBox", Text=(
        f"SHOBS-FLUX bench{', step 2' if bias else ''}: flats. {'Cap off. ' if bias else ''}Panel ON, at the brightness the "
        f"plan was made for, everything else dark. Don't touch the panel or the scope after this. Then continue: the panel "
        f"warms up for {WARM_UP_MIN} minutes, and the flats follow by themselves.")))
    steps += [] if bias else cool
    steps += [_item("Utility.WaitForTimeSpan", Time=float(WARM_UP_MIN * 60)),
              pairs("Reference, start", ref), pairs("Flat pairs, first half", first),
              pairs("Reference, middle", ref), pairs("Flat pairs, second half", second),
              pairs("Reference, end", ref)]

    def target(ids):
        return {"Target": {"$id": ids.new(), "$type": "NINA.Astrometry.InputTarget, NINA.Astrometry", "Expanded": True,
                           "TargetName": name, "PositionAngle": 0.0,
                           "InputCoordinates": {"$id": ids.new(),
                                                "$type": "NINA.Astrometry.InputCoordinates, NINA.Astrometry",
                                                "RAHours": 0, "RAMinutes": 0, "RASeconds": 0.0, "NegativeDec": False,
                                                "DecDegrees": 0, "DecMinutes": 0, "DecSeconds": 0.0}},
                "ExposureInfoListExpanded": False,
                "ExposureInfoList": {"$id": ids.new(), "$type": _EXPOSURE_INFO, "$values": []}}
    end = [_item("Camera.WarmCamera", Duration=0.0)] if cool else []
    return _container("SequenceRootContainer", name,
                      [_container("StartAreaContainer", "Start"),
                       _container("TargetAreaContainer", "Targets",
                                  [_container("DeepSkyObjectContainer", name, steps, target)]),
                       _container("EndAreaContainer", "End", end)])(_Ids(), None)


def text(root: dict) -> str:
    """The file's text, laid out as NINA writes it (two spaces, Windows line ends)."""
    return json.dumps(root, indent=2, ensure_ascii=False).replace("\n", "\r\n") + "\r\n"
