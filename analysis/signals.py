"""Confluence signal engine with hard WAIT filters and a signal lifecycle.

Phase 6 converts the Phase 5 technical read into an advisory CALL / PUT / WAIT
card. The contract is intentionally conservative:

* The score is a **technical checklist score**, built from independent
  measurements, not a probability of winning.
* Direction is only emitted when every hard filter passes: the frame must be
  usable, data quality must clear its threshold, capture must be healthy and
  fresh, latency must be within bounds, the confluence score must reach the
  minimum, the two sides must be separated enough, and the expiration profiles
  must agree on the winning side.
* A candidate must persist for ``confirm_frames`` distinct analyzed frames
  before it becomes a signal. Confirmed signals are valid for the selected
  expiration in seconds, then expire. A failed gate or an opposing read retracts
  the signal immediately. Nothing is executed: this module only classifies.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from analysis.quality import MAX_FRAME_AGE_S, MIN_FPS, DataQuality
from analysis.technical import MIN_TECH_CANDLES, TechnicalSnapshot
from config import SignalConfig
from vision.screen_capture import CaptureStats

CALL = "CALL"
PUT = "PUT"
WAIT = "WAIT"

BULLISH = "bullish"
BEARISH = "bearish"
NEUTRAL = "neutral"

# Signal lifecycle states.
IDLE = "IDLE"
BLOCKED = "BLOCKED"
CONFIRMING = "CONFIRMING"
CONFIRMED = "CONFIRMED"
EXPIRED = "EXPIRED"
INVALIDATED = "INVALIDATED"
CANCELLED = "CANCELLED"

# Terminal states are shown for a moment so the card does not flicker.
TERMINAL_HOLD_S = 2.0

CONFIRM_FRAMES = 3

# Weighted checklist. The seven groups sum to 100 and are all derived from the
# visible-candle measurements; none of them is a probability.
CHECKLIST_WEIGHTS: tuple[tuple[str, str, float], ...] = (
    ("profiles", "Expiration profiles agree", 30.0),
    ("horizons", "Horizons agree", 20.0),
    ("ema", "EMA alignment", 10.0),
    ("macd", "MACD histogram", 10.0),
    ("rsi", "RSI on the winning side", 10.0),
    ("structure", "Swing structure", 10.0),
    ("slope", "Slope direction", 10.0),
)


@dataclass(frozen=True)
class Gate:
    """One hard filter in the WAIT checklist."""

    key: str
    label: str
    passed: bool
    detail: str = ""


@dataclass(frozen=True)
class SignalAssessment:
    """Result of evaluating one frame against the signal contract."""

    direction: str
    state: str
    bull_score: float
    bear_score: float
    separation: float
    score: float
    quality_score: float | None
    quality_level: str
    gates: tuple[Gate, ...]
    reasons: tuple[str, ...]
    agreement: str
    expiration: int | None
    expires_in: float | None
    candidate_direction: str | None
    candidate_count: int
    confirm_required: int
    candles: int

    @property
    def active(self) -> bool:
        return self.state == CONFIRMED and self.direction in (CALL, PUT)

    @property
    def blocked(self) -> bool:
        return not all(gate.passed for gate in self.gates)

    @property
    def gate_map(self) -> dict[str, Gate]:
        return {gate.key: gate for gate in self.gates}

    @property
    def status(self) -> str:
        if self.state == CONFIRMING and self.candidate_direction:
            return (
                f"CONFIRMING {self.candidate_direction} "
                f"{self.candidate_count}/{self.confirm_required}"
            )
        if self.state == CONFIRMED and self.direction != WAIT:
            return f"CONFIRMED {self.direction}"
        if self.state == BLOCKED and self.reasons:
            return "BLOCKED"
        return self.state


@dataclass
class _Confirmed:
    direction: str
    score: float
    expiration: int
    confirmed_at: float
    expires_at: float


@dataclass
class SignalEngine:
    """Stateful evaluator: scoring, hard filters and the signal lifecycle."""

    confirm_frames: int = CONFIRM_FRAMES
    _confirmed: _Confirmed | None = field(default=None, init=False)
    _candidate_direction: str | None = field(default=None, init=False)
    _candidate_count: int = field(default=0, init=False)
    _last_frame_id: object | None = field(default=None, init=False)
    _terminal_state: str | None = field(default=None, init=False)
    _terminal_until: float = field(default=0.0, init=False)

    def reset(self) -> None:
        self._confirmed = None
        self._candidate_direction = None
        self._candidate_count = 0
        self._last_frame_id = None
        self._terminal_state = None
        self._terminal_until = 0.0

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    def _checklist(self, snapshot: TechnicalSnapshot, side: str) -> float:
        """Weighted checklist score for one direction (0-100)."""
        available = [item for item in snapshot.strategies if item.available]
        strengths = sum(item.strength for item in available)
        if strengths > 0:
            agreement = sum(
                item.strength
                for item in available
                if item.direction == ("bullish" if side == CALL else "bearish")
            ) / strengths
        else:
            agreement = 0.0

        horizons = [item for item in snapshot.horizons if item.available]
        if horizons:
            horizon_hits = sum(
                1
                for item in horizons
                if item.direction == ("bullish" if side == CALL else "bearish")
            )
            horizon_agreement = horizon_hits / len(horizons)
        else:
            horizon_agreement = 0.0

        primary = snapshot.primary
        side_name = BULLISH if side == CALL else BEARISH
        ema = 1.0 if primary.ema_state == (
            "fast above slow" if side == CALL else "fast below slow"
        ) else 0.0
        macd = 1.0 if primary.macd_hist is not None and (
            primary.macd_hist > 0 if side == CALL else primary.macd_hist < 0
        ) else 0.0
        rsi = 0.0
        if primary.rsi is not None:
            if side == CALL:
                # Stretched highs earn no credit: the move may be exhausted.
                rsi = 1.0 if 55.0 <= primary.rsi < 78.0 else 0.0
            else:
                rsi = 1.0 if 22.0 < primary.rsi <= 45.0 else 0.0
        structure = 1.0 if primary.structure.direction == side_name else 0.0
        slope = 0.0
        if primary.slope_pct is not None:
            slope = 1.0 if (
                primary.slope_pct > 0 if side == CALL else primary.slope_pct < 0
            ) else 0.0

        fractions = {
            "profiles": agreement,
            "horizons": horizon_agreement,
            "ema": ema,
            "macd": macd,
            "rsi": rsi,
            "structure": structure,
            "slope": slope,
        }
        total = sum(
            weight * fractions.get(key, 0.0) for key, _label, weight in CHECKLIST_WEIGHTS
        )
        return round(max(0.0, min(100.0, total)), 1)

    def _winning_expiration(
        self, snapshot: TechnicalSnapshot, direction: str, signals: SignalConfig
    ) -> int | None:
        wanted = BULLISH if direction == CALL else BEARISH
        candidates = [
            item
            for item in snapshot.strategies
            if item.available
            and item.seconds in signals.expirations
            and item.direction == wanted
        ]
        if not candidates:
            return None
        chosen = max(candidates, key=lambda item: (item.strength, -item.seconds))
        return chosen.seconds

    # ------------------------------------------------------------------
    # Hard filters
    # ------------------------------------------------------------------
    def _gates(
        self,
        *,
        snapshot: TechnicalSnapshot | None,
        quality: DataQuality | None,
        stats: CaptureStats | None,
        processing_ms: float,
        signals: SignalConfig,
        bull: float,
        bear: float,
    ) -> tuple[Gate, ...]:
        gates: list[Gate] = []

        has_read = snapshot is not None and snapshot.sufficient
        gates.append(
            Gate(
                "technical",
                f"Technical read ({MIN_TECH_CANDLES}+ visible candles)",
                has_read,
                ""
                if has_read
                else (
                    f"only {snapshot.candle_count if snapshot else 0} visible "
                    f"candle(s); at least {MIN_TECH_CANDLES} are required"
                ),
            )
        )

        usable = bool(quality is not None and quality.usable)
        gates.append(
            Gate(
                "quality",
                "Data quality is usable",
                usable,
                ""
                if usable
                else (
                    quality.reasons[0]
                    if quality is not None and quality.reasons
                    else "no validated data-quality verdict for this frame"
                ),
            )
        )

        dq_ok = bool(
            quality is not None
            and quality.usable
            and quality.score >= signals.data_quality_threshold
        )
        gates.append(
            Gate(
                "quality_score",
                f"Data quality \u2265 {signals.data_quality_threshold}/100",
                dq_ok,
                ""
                if dq_ok
                else (
                    f"data quality is {quality.score:.0f}/100"
                    if quality is not None
                    else "data quality is unavailable"
                ),
            )
        )

        capture_ok = bool(
            stats is not None
            and str(getattr(stats, "state", "")) == "RUNNING"
            and float(getattr(stats, "measured_fps", 0.0) or 0.0) >= MIN_FPS
            and int(getattr(stats, "frames", 0) or 0) >= 3
        )
        gates.append(
            Gate(
                "capture",
                f"Capture healthy (\u2265 {MIN_FPS:.1f} FPS)",
                capture_ok,
                ""
                if capture_ok
                else (
                    "capture is not running"
                    if stats is None or str(getattr(stats, "state", "")) != "RUNNING"
                    else f"capture rate is below {MIN_FPS:.1f} FPS or still warming up"
                ),
            )
        )

        age = getattr(stats, "last_frame_age_s", None)
        age_ok = bool(
            capture_ok and age is not None and float(age) <= MAX_FRAME_AGE_S
        )
        gates.append(
            Gate(
                "freshness",
                f"Frame age \u2264 {MAX_FRAME_AGE_S:.0f} s",
                age_ok,
                ""
                if age_ok
                else (
                    "frame age is unavailable"
                    if age is None
                    else f"frame is {float(age):.2f} s old"
                ),
            )
        )

        latency = None
        if stats is not None:
            latency = float(getattr(stats, "avg_capture_ms", 0.0) or 0.0) + float(
                processing_ms or 0.0
            )
        latency_ok = bool(
            latency is not None and latency <= float(signals.latency_threshold_ms)
        )
        gates.append(
            Gate(
                "latency",
                f"Latency \u2264 {signals.latency_threshold_ms} ms",
                latency_ok,
                ""
                if latency_ok
                else (
                    "latency is unavailable"
                    if latency is None
                    else f"combined latency is {latency:.0f} ms"
                ),
            )
        )

        score = max(bull, bear)
        score_ok = score >= float(signals.min_score)
        gates.append(
            Gate(
                "score",
                f"Confluence \u2265 {signals.min_score}/100",
                score_ok,
                "" if score_ok else f"best side is {score:.0f}/100",
            )
        )

        separation = abs(bull - bear)
        separation_ok = separation >= float(signals.min_score_difference)
        gates.append(
            Gate(
                "separation",
                f"Separation \u2265 {signals.min_score_difference}",
                separation_ok,
                "" if separation_ok else f"separation is {separation:.0f}",
            )
        )

        agreement = snapshot.agreement if snapshot is not None else "insufficient"
        aligned = (
            agreement == "aligned bullish" and bull > bear
        ) or (agreement == "aligned bearish" and bear > bull)
        gates.append(
            Gate(
                "agreement",
                "Expiration profiles aligned",
                aligned,
                "" if aligned else f"profiles are {agreement}",
            )
        )

        expiration = (
            self._winning_expiration(snapshot, CALL if bull >= bear else PUT, signals)
            if snapshot is not None
            else None
        )
        gates.append(
            Gate(
                "expiration",
                "Winning expiration is available",
                expiration is not None,
                "" if expiration is not None else "no expiration profile agrees",
            )
        )
        return tuple(gates)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def evaluate(
        self,
        *,
        technical: TechnicalSnapshot | None,
        quality: DataQuality | None,
        stats: CaptureStats | None,
        processing_ms: float,
        signals: SignalConfig,
        now: float,
        frame_id: object | None = None,
    ) -> SignalAssessment:
        bull = self._checklist(technical, CALL) if technical is not None else 0.0
        bear = self._checklist(technical, PUT) if technical is not None else 0.0
        separation = abs(bull - bear)

        gates = self._gates(
            snapshot=technical,
            quality=quality,
            stats=stats,
            processing_ms=processing_ms,
            signals=signals,
            bull=bull,
            bear=bear,
        )
        gates_passed = all(gate.passed for gate in gates)

        if bull > bear:
            candidate_direction: str | None = CALL
        elif bear > bull:
            candidate_direction = PUT
        else:
            candidate_direction = None

        new_frame = frame_id is not None and frame_id != self._last_frame_id
        self._last_frame_id = frame_id

        # Expiry takes priority over new candidates.
        if self._confirmed is not None and now >= self._confirmed.expires_at:
            self._confirmed = None
            self._candidate_direction = None
            self._candidate_count = 0
            self._terminal_state = EXPIRED
            self._terminal_until = now + TERMINAL_HOLD_S

        state: str
        in_terminal_hold = (
            self._terminal_state is not None and now < self._terminal_until
        )
        if self._confirmed is not None and not gates_passed:
            # A failed hard gate retracts an active direction immediately. The
            # hold only controls display after retraction.
            self._confirmed = None
            self._terminal_state = INVALIDATED
            self._terminal_until = now + TERMINAL_HOLD_S
            self._candidate_direction = None
            self._candidate_count = 0
            state = INVALIDATED
        elif (
            self._confirmed is not None
            and candidate_direction != self._confirmed.direction
        ):
            # An opposing read retracts the old direction and starts a fresh
            # confirmation candidate for the other side.
            self._confirmed = None
            self._terminal_state = None
            self._candidate_direction = candidate_direction
            self._candidate_count = 1
            state = CONFIRMING
        elif in_terminal_hold:
            self._candidate_direction = None
            self._candidate_count = 0
            state = self._terminal_state
        elif not gates_passed or candidate_direction is None:
            self._candidate_direction = None
            self._candidate_count = 0
            if technical is None and quality is None:
                state = IDLE
            else:
                state = BLOCKED
        else:
            self._terminal_state = None
            if self._confirmed is not None:
                state = CONFIRMED
            else:
                if self._candidate_direction == candidate_direction:
                    if new_frame:
                        self._candidate_count += 1
                else:
                    self._candidate_direction = candidate_direction
                    self._candidate_count = 1
                if self._candidate_count >= self.confirm_frames:
                    expiration = self._winning_expiration(
                        technical, candidate_direction, signals
                    )
                    if expiration is not None:
                        self._confirmed = _Confirmed(
                            direction=candidate_direction,
                            score=max(bull, bear),
                            expiration=expiration,
                            confirmed_at=now,
                            expires_at=now + float(expiration),
                        )
                        state = CONFIRMED
                    else:  # pragma: no cover - guarded by the expiration gate
                        state = BLOCKED
                else:
                    state = CONFIRMING

        direction = WAIT
        expires_in: float | None = None
        expiration: int | None = None
        if state == CONFIRMED and self._confirmed is not None:
            direction = self._confirmed.direction
            expiration = self._confirmed.expiration
            expires_in = max(0.0, self._confirmed.expires_at - now)

        reasons = tuple(
            gate.detail or gate.label for gate in gates if not gate.passed
        )
        if state == CONFIRMING and candidate_direction is not None:
            reasons = (
                f"candidate {candidate_direction} is confirming "
                f"({self._candidate_count}/{self.confirm_frames} frames)"
            )
        elif state == EXPIRED:
            reasons = ("the confirmed signal reached its expiration",)
        elif state == INVALIDATED:
            reasons = ("a hard filter failed or the read reversed",)
        elif not reasons and state == CONFIRMED:
            reasons = ()

        return SignalAssessment(
            direction=direction,
            state=state,
            bull_score=bull,
            bear_score=bear,
            separation=separation,
            score=max(bull, bear),
            quality_score=quality.score if quality is not None else None,
            quality_level=quality.level if quality is not None else "unavailable",
            gates=gates,
            reasons=reasons,
            agreement=technical.agreement if technical is not None else "insufficient",
            expiration=expiration,
            expires_in=expires_in,
            candidate_direction=self._candidate_direction
            if state == CONFIRMING
            else None,
            candidate_count=self._candidate_count if state == CONFIRMING else 0,
            confirm_required=self.confirm_frames,
            candles=technical.candle_count if technical is not None else 0,
        )
