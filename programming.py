# SPDX-License-Identifier: GPL-3.0-only
"""Preflight, planned changes and independent verification for Studio."""

from dataclasses import dataclass
from pathlib import Path

from diagnostics import report
from m1225 import MobileCodeplug, NO_ALIAS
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


def validated_changes(source, target, *, allow_accessories, experimental_rx=False, allow_reorder=False):
    """Reconstruct target from edited settings and check every resulting byte."""
    old, new = mobile(source), mobile(target)
    descriptions = []
    original_order, new_order = old.alias_indices(), new.alias_indices()
    if original_order != new_order:
        if (not allow_reorder or len(set(original_order)) != old.count
                or NO_ALIAS in original_order or old.count != new.count
                or set(original_order) != set(new_order)):
            raise ValueError('Channel structure changes are archive drafts pending scan-reference verification.')
        for destination, identifier in enumerate(new_order, 1):
            previous = original_order.index(identifier) + 1
            if previous != destination:
                descriptions.append(f'Channel {previous} moves to {destination}.')
            position = old.alias_indices().index(identifier) + 1
            if position != destination:
                old.move_channel(position, destination)
    for existing, revised in zip(old.rows(), new.rows()):
        if revised.experimental_rx:
            if not experimental_rx:
                raise ValueError('Experimental RX requires an explicit bench-mode write.')
            if existing.tx_hz is not None:
                raise ValueError('An experimental frequency requires an existing receive-only channel.')
            if old.talk_frequency(existing.number) != new.talk_frequency(revised.number):
                raise ValueError('The original in-band talkaround word must remain unchanged.')
            if existing.rx_hz != revised.rx_hz:
                descriptions.append(f'Channel {revised.number} · Experimental RX. Primary TX disabled. '
                                    'Talkaround word remains in band.')
        for field, label in (('alias', 'Alias'), ('rx_hz', 'RX'), ('tx_hz', 'TX'),
                             ('rx_tone', 'RX tone'), ('tx_tone', 'TX tone')):
            before, after = getattr(existing, field), getattr(revised, field)
            if before != after:
                if field.endswith('_hz'):
                    before, after = format_frequency(before), format_frequency(after)
                descriptions.append(f'Channel {existing.number} · {label}   {before} → {after}')
        old.set_channel(existing.number, alias=revised.alias,
                        rx_hz=revised.rx_hz, tx_hz=revised.tx_hz,
                        rx_tone=revised.rx_tone, tx_tone=revised.tx_tone,
                        experimental_rx=experimental_rx)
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
    experimental_rx: bool = False
    allow_reorder: bool = False


def prepare_write(device, edit_baseline, edited, reference, directory, *, experimental_rx=False,
                  allow_reorder=False):
    """Read the active radio once, back it up, and validate the reviewed target."""
    edit_baseline, edited, reference = (bytes(value[:SIZE]) for value in
                                        (edit_baseline, edited, reference))
    validated_changes(edit_baseline, edited, allow_accessories=True, experimental_rx=experimental_rx,
                      allow_reorder=allow_reorder)
    # Compare a previous experiment to the RSS reference through its in-band baseline.
    reference_target = mobile(edit_baseline)
    for row in reference_target.rows():
        if row.experimental_rx:
            reference_target.set_channel(row.number, rx_hz=reference_target.talk_frequency(row.number))
    validated_changes(reference, reference_target.data, allow_accessories=True, allow_reorder=True)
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
    changes = validated_changes(before, target, allow_accessories=True, experimental_rx=experimental_rx,
                                allow_reorder=allow_reorder)
    return WritePlan(device, before, bytes(target), changes, backup, experimental_rx, allow_reorder)


def program(plan, directory, confirm):
    """Write an explicitly authorized plan and verify a fresh full read."""
    changes = validated_changes(plan.before, plan.target, allow_accessories=True,
                                experimental_rx=plan.experimental_rx, allow_reorder=plan.allow_reorder)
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
