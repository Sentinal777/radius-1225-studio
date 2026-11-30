# SPDX-License-Identifier: GPL-3.0-only
"""Preflight, planned changes and independent verification for Studio."""

from dataclasses import dataclass
from pathlib import Path

from diagnostics import report
from m1225 import MobileCodeplug
import native_read
import native_write
from radius_core import Archive, SIZE


def accessory_settings(data):
    cos = next((name for name, values in native_write.COS.items()
                if tuple(data[index] for index in (0x52, 0x56)) == values), None)
    audio = next((name for name, value in native_write.AUDIO.items()
                  if data[0x46] == value), None)
    if cos is None or audio is None:
        raise ValueError('Unrecognized accessory pin or audio settings.')
    return cos, audio


def apply_accessories(data, cos, audio):
    accessory_settings(data)
    if cos not in native_write.COS or audio not in native_write.AUDIO:
        raise ValueError('Choose a supported pin 8 function and RX audio mode.')
    data[0x52], data[0x56] = native_write.COS[cos]
    data[0x46] = native_write.AUDIO[audio]
    data[0x6b] = -sum(data[0x3a:0x6b]) & 255


def mobile(data):
    return MobileCodeplug(Archive.load(bytes(data[:SIZE])))


def validated_changes(source, target, *, allow_accessories):
    """Reconstruct target from edited settings and check every resulting byte."""
    old, new = mobile(source), mobile(target)
    if old.count != new.count:
        raise ValueError('Channel count changed. This writer requires the same supported layout.')
    descriptions = []
    for existing, revised in zip(old.rows(), new.rows()):
        for field, label in (('alias', 'Alias'), ('rx_hz', 'RX'), ('tx_hz', 'TX'),
                             ('rx_tone', 'RX tone'), ('tx_tone', 'TX tone')):
            before, after = getattr(existing, field), getattr(revised, field)
            if before != after:
                if field.endswith('_hz'):
                    before, after = format_frequency(before), format_frequency(after)
                descriptions.append(f'Channel {existing.number} · {label}   {before} → {after}')
        old.set_channel(existing.number, alias=revised.alias,
                        rx_hz=revised.rx_hz, tx_hz=revised.tx_hz,
                        rx_tone=revised.rx_tone, tx_tone=revised.tx_tone)
    if allow_accessories:
        prior, desired = accessory_settings(old.data), accessory_settings(new.data)
        for label, before, after in zip(('Pin 8', 'RX audio'), prior, desired):
            if before != after:
                descriptions.append(f'{label}   {before} → {after}')
        apply_accessories(old.data, *desired)
    if old.data != new.data:
        raise ValueError('Configuration changes include bytes outside verified settings.')
    return tuple(descriptions)


def format_frequency(hz):
    return 'Receive only' if hz is None else f'{hz / 1_000_000:.6f} MHz'


@dataclass(frozen=True)
class WritePlan:
    device: str
    before: bytes
    target: bytes
    changes: tuple[str, ...]
    backup: Path


def prepare_write(device, edit_baseline, edited, reference, directory):
    """Read the active radio once, back it up, and validate the reviewed target."""
    edit_baseline, edited, reference = (bytes(value[:SIZE]) for value in
                                        (edit_baseline, edited, reference))
    validated_changes(edit_baseline, edited, allow_accessories=True)
    # A verified RSS model and a working radio must share identity and calibration.
    validated_changes(reference, edit_baseline, allow_accessories=True)
    if native_write.choose_port(device) != device:
        raise ValueError('Programming cable changed.')
    with native_write.open_port(device) as port:
        before = native_read.read_radio(port)
    backup = native_write.save_unique(directory, 'pre-write', before)
    live_accessories = native_write.ALLOWED
    if any(old != live for index, (old, live) in enumerate(zip(edit_baseline, before))
           if index not in live_accessories):
        raise ValueError('Connected radio configuration differs from the editing baseline. Read it again before editing.')
    # Start with fresh hardware bytes, including accessory settings left untouched in Studio.
    target = bytearray(edited)
    base_settings = accessory_settings(edit_baseline)
    requested = accessory_settings(edited)
    actual = accessory_settings(before)
    apply_accessories(target, *(live if base == update else update
                                for base, update, live in zip(base_settings, requested, actual)))
    changes = validated_changes(before, target, allow_accessories=True)
    return WritePlan(device, before, bytes(target), changes, backup)


def program(plan, directory, confirm):
    """Write an explicitly authorized plan and verify a fresh full read."""
    changes = validated_changes(plan.before, plan.target, allow_accessories=True)
    if not changes or changes != plan.changes:
        raise ValueError('The reviewed write plan changed or is empty.')
    if plan.backup.read_bytes() != plan.before:
        raise ValueError('The complete pre-write backup no longer matches the plan.')
    native_write.save_unique(directory, 'write-target', plan.target)
    if not confirm('write', plan):
        return False
    if native_write.choose_port(plan.device) != plan.device:
        raise ValueError('Programming cable changed after preflight.')
    with native_write.open_port(plan.device) as port:
        native_write.send_write_session(port, plan.before,
                                        list(native_write.block_requests(plan.target)))
    if not confirm('verify', plan):
        raise RuntimeError('Programming acknowledgments received. Independent readback is pending.')
    if native_write.choose_port(plan.device) != plan.device:
        raise ValueError('Programming cable changed before verification.')
    with native_write.open_port(plan.device) as port:
        actual = native_read.read_radio(port)
    native_write.save_unique(directory, 'post-write', actual)
    if actual != plan.target:
        differences = sum(a != b for a, b in zip(actual, plan.target))
        raise ValueError(f'Independent readback differs in {differences} bytes. Preserve the backup and diagnostic log.')
    report('VERIFIED: all 640 readback bytes match the intended configuration.')
    return True
