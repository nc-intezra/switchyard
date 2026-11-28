"""The change workflow: dry-run, apply, confirm and roll back, device by device.

Device work runs in background threads. Every worker uses its own database
session and updates its own ChangeTarget row, so the GUI can poll progress.
Applies, confirms and rollbacks are written to the audit log per device,
including the diff that was committed.
"""

import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from switchyard.core import audit
from switchyard.core.config import Settings
from switchyard.core.secrets import SecretBox, SecretsUnavailable
from switchyard.drivers.base import DeviceDriver, DeviceTarget, DriverError, Platform
from switchyard.drivers.registry import DriverFactory, capabilities, default_factory
from switchyard.inventory import groups as group_logic
from switchyard.models import (
    Change,
    ChangeMode,
    ChangeStatus,
    ChangeTarget,
    Device,
    DeviceGroup,
    TargetStatus,
    utcnow,
)

log = logging.getLogger(__name__)


class ChangeError(Exception):
    """A request that can't be carried out in the change's current state."""


class InlineExecutor(Executor):
    """Runs submitted work immediately. Used by tests."""

    def submit(self, fn, /, *args, **kwargs):
        from concurrent.futures import Future

        future: Future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as exc:  # noqa: BLE001
            future.set_exception(exc)
        return future


@dataclass
class ChangeService:
    sessions: sessionmaker
    settings: Settings
    secrets: SecretBox
    jobs: Executor
    driver_factory: DriverFactory = default_factory

    # --- creating -------------------------------------------------------------

    def create(
        self,
        db: Session,
        *,
        actor: str,
        title: str,
        description: str | None,
        mode: ChangeMode,
        candidate: str,
        device_ids: list[int],
        group_id: int | None,
        stop_on_failure: bool,
        confirm_timeout: int | None,
        client_addr: str | None = None,
    ) -> Change:
        devices: dict[int, Device] = {}
        group = None
        if group_id is not None:
            group = db.get(DeviceGroup, group_id)
            if group is None:
                raise ChangeError("Group not found")
            devices.update({d.id: d for d in group_logic.resolve(db, group)})
        for device_id in device_ids:
            device = db.get(Device, device_id)
            if device is None or device.removed_from_source_at is not None:
                raise ChangeError(f"Device {device_id} not found")
            devices[device.id] = device
        if not devices:
            raise ChangeError("Pick at least one device or a group with devices in it")
        if not candidate.strip():
            raise ChangeError("The candidate config is empty")
        if confirm_timeout is not None and (
            confirm_timeout < 60 or confirm_timeout > 3600 or confirm_timeout % 60
        ):
            raise ChangeError("The confirm timer must be whole minutes between 1 and 60")
        for d in devices.values():
            caps = capabilities(d.platform) if d.platform else None
            if caps is None:
                continue  # reported per device by the dry-run
            if mode == ChangeMode.replace and not caps.replace:
                raise ChangeError(f"{d.name} ({d.platform.value}) can't replace its whole config")
            if confirm_timeout and not caps.commit_confirm:
                raise ChangeError(f"{d.name} ({d.platform.value}) doesn't support commit-confirm")

        change = Change(
            title=title,
            description=description,
            created_by=actor,
            group_id=group.id if group else None,
            group_name=group.name if group else None,
            mode=mode,
            candidate=candidate,
            stop_on_failure=stop_on_failure,
            confirm_timeout=confirm_timeout,
            targets=[
                ChangeTarget(
                    device_id=d.id,
                    device_name=d.name,
                    host=d.host,
                    platform=d.platform.value if d.platform else None,
                )
                for d in devices.values()
            ],
        )
        db.add(change)
        db.commit()
        audit.record(
            db,
            action="change.create",
            outcome="success",
            actor=actor,
            target=f"change #{change.id}",
            client_addr=client_addr,
            detail={
                "title": title,
                "mode": mode.value,
                "group": change.group_name,
                "devices": sorted(t.device_name for t in change.targets),
                "candidate": candidate,
            },
        )
        return change

    # --- helpers ----------------------------------------------------------------

    def _target_for(self, db: Session, row: ChangeTarget) -> DeviceTarget:
        device = db.get(Device, row.device_id) if row.device_id else None
        if device is None:
            raise DriverError("the device no longer exists")
        if device.platform is None:
            raise DriverError(f"unsupported platform ({device.netbox_platform or 'none set'})")
        if not device.host:
            raise DriverError("the device has no IP address or host name")
        cred = device.credential
        if cred is None:
            raise DriverError("no credential is assigned to this device")
        try:
            password = self.secrets.decrypt(cred.password_encrypted)
            enable = (
                self.secrets.decrypt(cred.enable_secret_encrypted)
                if cred.enable_secret_encrypted
                else None
            )
        except SecretsUnavailable as exc:
            raise DriverError(str(exc)) from exc
        return DeviceTarget(
            hostname=device.name,
            host=device.host,
            platform=device.platform,
            port=device.port,
            username=cred.username,
            password=password,
            enable_secret=enable,
        )

    def _submit(self, job: Callable[..., None], change_id: int, *args: Any) -> None:
        """Run a job in the background. If it crashes, log it and mark the change failed."""

        def done(future) -> None:
            exc = future.exception()
            if exc is None:
                return
            log.error("change %s job %s crashed", change_id, job.__name__, exc_info=exc)
            with self.sessions() as db:
                change = db.get(Change, change_id)
                if change is not None:
                    change.status = ChangeStatus.failed
                    db.commit()
                    audit.record(
                        db,
                        action="change.job_crashed",
                        outcome="failure",
                        actor="system",
                        target=f"change #{change_id}",
                        message=f"{job.__name__}: {exc}",
                    )

        self.jobs.submit(job, change_id, *args).add_done_callback(done)

    def _driver(self, db: Session, row: ChangeTarget) -> DeviceDriver:
        return self.driver_factory(self._target_for(db, row), self.settings)

    def _for_each(
        self,
        change_id: int,
        statuses: Iterable[TargetStatus],
        work: Callable[[Session, ChangeTarget, threading.Event], None],
        stop_on_failure: bool = False,
    ) -> None:
        """Run work(target) for matching targets, change_concurrency at a time."""
        with self.sessions() as db:
            ids = list(
                db.scalars(
                    select(ChangeTarget.id).where(
                        ChangeTarget.change_id == change_id,
                        ChangeTarget.status.in_(list(statuses)),
                    )
                )
            )
        stop = threading.Event()

        def run(target_id: int) -> None:
            with self.sessions() as db:
                row = db.get(ChangeTarget, target_id)
                name = row.device_name
                if stop.is_set():
                    row.status = TargetStatus.skipped
                    row.error = "skipped after an earlier device failed"
                    db.commit()
                    return
                try:
                    work(db, row, stop)
                except Exception as exc:  # a bug, not a device error: record it
                    log.exception("change %s target %s crashed", change_id, name)
                    db.rollback()
                    row = db.get(ChangeTarget, target_id)
                    row.error = f"internal error: {exc}"
                    if row.status == TargetStatus.rolling_back:
                        row.status = TargetStatus.rollback_failed
                    elif row.status in (TargetStatus.applying, TargetStatus.pending_confirm):
                        row.status = TargetStatus.apply_failed
                    else:
                        row.status = TargetStatus.diff_failed
                    db.commit()
                    if stop_on_failure:
                        stop.set()

        workers = max(1, self.settings.change_concurrency)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(run, ids))

    # --- dry-run ------------------------------------------------------------------

    def start_dry_run(self, db: Session, change: Change, actor: str, client_addr: str | None):
        if change.status not in (ChangeStatus.draft, ChangeStatus.ready):
            raise ChangeError(f"Can't dry-run a change that is {change.status.value}")
        change.status = ChangeStatus.dry_running
        for t in change.targets:
            t.status = TargetStatus.diffing
            t.dry_run_diff = None
            t.error = None
            t.warnings = []
        db.commit()
        self._submit(self._dry_run_job, change.id, actor, client_addr)

    def _dry_run_job(self, change_id: int, actor: str, client_addr: str | None) -> None:
        with self.sessions() as db:
            change = db.get(Change, change_id)
            candidate, replace = change.candidate, change.mode == ChangeMode.replace

        def work(db: Session, row: ChangeTarget, stop: threading.Event) -> None:
            try:
                driver = self._driver(db, row)
                with driver:
                    result = driver.diff(candidate, replace=replace)
                row.dry_run_diff = result.diff
                row.diff_source = result.source.value
                row.warnings = result.warnings
                row.status = TargetStatus.changes if result.has_changes else TargetStatus.no_changes
            except DriverError as exc:
                row.status = TargetStatus.diff_failed
                row.error = str(exc)
            db.commit()

        self._for_each(change_id, [TargetStatus.diffing], work)

        with self.sessions() as db:
            change = db.get(Change, change_id)
            change.status = ChangeStatus.ready
            change.dry_run_at = utcnow()
            db.commit()
            audit.record(
                db,
                action="change.dry_run",
                outcome="success"
                if not any(t.status == TargetStatus.diff_failed for t in change.targets)
                else "failure",
                actor=actor,
                target=f"change #{change.id}",
                client_addr=client_addr,
                detail={t.device_name: t.status.value for t in change.targets},
            )

    # --- apply ----------------------------------------------------------------------

    def start_apply(self, db: Session, change: Change, actor: str, client_addr: str | None):
        if change.status != ChangeStatus.ready:
            raise ChangeError("Run a dry-run first; only a dry-run change can be applied")
        if not any(t.status == TargetStatus.changes for t in change.targets):
            raise ChangeError("The dry-run found nothing to change")
        change.status = ChangeStatus.applying
        change.applied_by = actor
        for t in change.targets:
            if t.status == TargetStatus.changes:
                t.status = TargetStatus.applying
        db.commit()
        self._submit(self._apply_job, change.id, actor, client_addr)

    def _apply_job(self, change_id: int, actor: str, client_addr: str | None) -> None:
        with self.sessions() as db:
            change = db.get(Change, change_id)
            candidate, replace = change.candidate, change.mode == ChangeMode.replace
            confirm_timeout, stop_on_failure = change.confirm_timeout, change.stop_on_failure
            title = change.title

        def work(db: Session, row: ChangeTarget, stop: threading.Event) -> None:
            try:
                driver = self._driver(db, row)
                with driver:
                    previous = driver.get_running_config()
                    row.previous_config_encrypted = self.secrets.encrypt(previous)
                    db.commit()
                    current = driver.diff(candidate, replace=replace)
                    if current.diff != (row.dry_run_diff or ""):
                        row.status = TargetStatus.drifted
                        row.error = (
                            "the device's config changed since the dry-run; "
                            "run the dry-run again to review the new diff"
                        )
                    else:
                        result = driver.apply(
                            candidate, replace=replace, confirm_timeout=confirm_timeout
                        )
                        row.applied_diff = result.diff
                        row.output = result.output or None
                        row.applied_at = utcnow()
                        row.status = (
                            TargetStatus.pending_confirm
                            if result.pending_confirm
                            else TargetStatus.applied
                        )
            except DriverError as exc:
                row.status = TargetStatus.apply_failed
                row.error = str(exc)
            db.commit()
            ok = row.status in (TargetStatus.applied, TargetStatus.pending_confirm)
            audit.record(
                db,
                action="change.apply.device",
                outcome="success" if ok else "failure",
                actor=actor,
                target=row.device_name,
                client_addr=client_addr,
                detail={
                    "change": change_id,
                    "title": title,
                    "host": row.host,
                    "status": row.status.value,
                    "diff": row.applied_diff,
                    "error": row.error,
                },
            )
            if not ok and stop_on_failure:
                stop.set()

        self._for_each(change_id, [TargetStatus.applying], work, stop_on_failure=stop_on_failure)

        with self.sessions() as db:
            change = db.get(Change, change_id)
            statuses = [t.status for t in change.targets if t.status != TargetStatus.no_changes]
            done = [
                s for s in statuses if s in (TargetStatus.applied, TargetStatus.pending_confirm)
            ]
            if TargetStatus.pending_confirm in statuses:
                change.status = ChangeStatus.pending_confirm
                change.confirm_deadline = utcnow() + timedelta(seconds=confirm_timeout or 0)
            elif done and len(done) == len(statuses):
                change.status = ChangeStatus.applied
            elif done:
                change.status = ChangeStatus.partially_applied
            else:
                change.status = ChangeStatus.failed
            change.applied_at = utcnow()
            db.commit()
            audit.record(
                db,
                action="change.apply",
                outcome="success" if change.status != ChangeStatus.failed else "failure",
                actor=actor,
                target=f"change #{change.id}",
                client_addr=client_addr,
                detail={
                    "title": change.title,
                    "status": change.status.value,
                    "devices": {t.device_name: t.status.value for t in change.targets},
                },
            )

    # --- confirm --------------------------------------------------------------------

    def expire_unconfirmed(self, db: Session, change: Change) -> None:
        """After the commit-confirm deadline, the devices have reverted on their own."""
        deadline = change.confirm_deadline
        if change.status != ChangeStatus.pending_confirm or deadline is None:
            return
        if deadline.tzinfo is None:  # SQLite drops the zone
            deadline = deadline.replace(tzinfo=utcnow().tzinfo)
        if utcnow() < deadline:
            return
        for t in change.targets:
            if t.status == TargetStatus.pending_confirm:
                t.status = TargetStatus.rolled_back
                t.error = "not confirmed in time; the device reverted the change itself"
        change.status = ChangeStatus.rolled_back
        change.rolled_back_at = deadline
        change.rolled_back_by = "commit-confirm timer"
        db.commit()
        audit.record(
            db,
            action="change.confirm_expired",
            outcome="success",
            actor="system",
            target=f"change #{change.id}",
            detail={"title": change.title},
        )

    def confirm(self, db: Session, change: Change, actor: str, client_addr: str | None) -> None:
        self.expire_unconfirmed(db, change)
        if change.status != ChangeStatus.pending_confirm:
            raise ChangeError("This change isn't waiting for confirmation")
        change.status = ChangeStatus.applying
        db.commit()
        self._submit(self._confirm_job, change.id, actor, client_addr)

    def _confirm_job(self, change_id: int, actor: str, client_addr: str | None) -> None:
        def work(db: Session, row: ChangeTarget, stop: threading.Event) -> None:
            try:
                driver = self._driver(db, row)
                with driver:
                    driver.confirm()
                row.status = TargetStatus.applied
                row.error = None
            except DriverError as exc:
                row.status = TargetStatus.apply_failed
                row.error = f"confirm failed, the device will revert: {exc}"
            db.commit()
            audit.record(
                db,
                action="change.confirm.device",
                outcome="success" if row.status == TargetStatus.applied else "failure",
                actor=actor,
                target=row.device_name,
                client_addr=client_addr,
                detail={"change": change_id, "error": row.error},
            )

        self._for_each(change_id, [TargetStatus.pending_confirm], work)
        with self.sessions() as db:
            change = db.get(Change, change_id)
            applied = [t for t in change.targets if t.status == TargetStatus.applied]
            failed = [t for t in change.targets if t.status == TargetStatus.apply_failed]
            change.status = (
                ChangeStatus.applied
                if applied and not failed
                else ChangeStatus.partially_applied
                if applied
                else ChangeStatus.failed
            )
            db.commit()

    # --- rollback --------------------------------------------------------------------

    def start_rollback(self, db: Session, change: Change, actor: str, client_addr: str | None):
        self.expire_unconfirmed(db, change)
        if change.status not in (
            ChangeStatus.applied,
            ChangeStatus.partially_applied,
            ChangeStatus.pending_confirm,
            ChangeStatus.failed,
        ):
            raise ChangeError(f"Can't roll back a change that is {change.status.value}")
        targets = [
            t
            for t in change.targets
            if t.status in (TargetStatus.applied, TargetStatus.pending_confirm)
        ]
        if not targets:
            raise ChangeError("No device has this change applied")
        targets = [t for t in targets if _can_roll_back(t.platform)]
        if not targets:
            raise ChangeError(
                "None of these devices can roll back automatically; "
                "make a new change that undoes it"
            )
        change.status = ChangeStatus.rolling_back
        for t in targets:
            t.status = TargetStatus.rolling_back
        db.commit()
        self._submit(self._rollback_job, change.id, actor, client_addr)

    def _rollback_job(self, change_id: int, actor: str, client_addr: str | None) -> None:
        def work(db: Session, row: ChangeTarget, stop: threading.Event) -> None:
            try:
                if row.previous_config_encrypted is None:
                    raise DriverError("no pre-change config was saved")
                previous = self.secrets.decrypt(row.previous_config_encrypted)
                driver = self._driver(db, row)
                with driver:
                    result = driver.rollback(previous)
                row.rollback_diff = result.diff
                row.status = TargetStatus.rolled_back
                row.error = None
            except (DriverError, SecretsUnavailable) as exc:
                row.status = TargetStatus.rollback_failed
                row.error = str(exc)
            db.commit()
            audit.record(
                db,
                action="change.rollback.device",
                outcome="success" if row.status == TargetStatus.rolled_back else "failure",
                actor=actor,
                target=row.device_name,
                client_addr=client_addr,
                detail={"change": change_id, "diff": row.rollback_diff, "error": row.error},
            )

        self._for_each(change_id, [TargetStatus.rolling_back], work)
        with self.sessions() as db:
            change = db.get(Change, change_id)
            failed = any(t.status == TargetStatus.rollback_failed for t in change.targets)
            change.status = ChangeStatus.failed if failed else ChangeStatus.rolled_back
            change.rolled_back_by = actor
            change.rolled_back_at = utcnow()
            db.commit()
            audit.record(
                db,
                action="change.rollback",
                outcome="failure" if failed else "success",
                actor=actor,
                target=f"change #{change.id}",
                client_addr=client_addr,
                detail={t.device_name: t.status.value for t in change.targets},
            )


BUSY_CHANGE = (ChangeStatus.dry_running, ChangeStatus.applying, ChangeStatus.rolling_back)
BUSY_TARGET = {
    TargetStatus.diffing: TargetStatus.diff_failed,
    TargetStatus.applying: TargetStatus.apply_failed,
    TargetStatus.rolling_back: TargetStatus.rollback_failed,
}


def recover_interrupted(db: Session) -> int:
    """On start: jobs that were running when Switchyard stopped can't finish."""
    changes = list(db.scalars(select(Change).where(Change.status.in_(BUSY_CHANGE))))
    for change in changes:
        for t in change.targets:
            if t.status in BUSY_TARGET:
                t.status = BUSY_TARGET[t.status]
                t.error = "Switchyard restarted while this ran; check the device"
        change.status = ChangeStatus.failed
        db.commit()
        audit.record(
            db,
            action="change.interrupted",
            outcome="failure",
            actor="system",
            target=f"change #{change.id}",
            message="Switchyard restarted while the change was running",
        )
    return len(changes)


def _can_roll_back(platform: str | None) -> bool:
    try:
        caps = capabilities(Platform(platform)) if platform else None
    except ValueError:
        return False
    return bool(caps and caps.rollback)


def make_service(app_state: Any) -> ChangeService:
    return ChangeService(
        sessions=app_state.db.sessionmaker,
        settings=app_state.settings,
        secrets=app_state.secrets,
        jobs=app_state.jobs,
        driver_factory=getattr(app_state, "driver_factory", None) or default_factory,
    )
