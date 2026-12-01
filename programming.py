# SPDX-License-Identifier: GPL-3.0-only
"""Preflight, planned changes and independent verification for Studio."""

from dataclasses import dataclass
from pathlib import Path

from diagnostics import report
from m1225 import BUTTON_FUNCTIONS, MobileCodeplug, NO_ALIAS
from m1225_accessories import OUTPUTS, PINS, PinSetting, accessory_mode, read_pins, set_rx_audio, store_pins
import native_read
import native_write
from radius_core import Archive, SIZE


def accessory_settings(data):
    code = read_pins(data)[8]
    cos = {OUTPUTS[0]: 'null', OUTPUTS[2]: 'pl', OUTPUTS[3]: 'csq'}.get(code.function)
    audio = 'flat' if data[0x46] & 0x02 else 'muted'
    if cos is None or code.direction != 'Output' or code.high:
        raise ValueError('Unrecognized legacy pin 8 setting.')
    return cos, audio


def apply_accessories(data, cos, audio):
    accessory_settings(data)
    if cos not in native_write.COS or audio not in native_write.AUDIO:
        raise ValueError('Choose a supported pin 8 function and RX audio mode.')
    pins = read_pins(data)
    pins[8] = PinSetting('Output', OUTPUTS[native_write.COS[cos][1] & 0x0f], False, False)
    store_pins(data, accessory_mode(data), pins)
    set_rx_audio(data, audio == 'flat')


def mobile(data):
    return MobileCodeplug(Archive.load(bytes(data[:SIZE])))


def button_name(code):
    return BUTTON_FUNCTIONS.get(code, f'Code 0x{code:02X}')


def priority_mode(settings):
    if settings.dual:
        return 'Dual'
    return 'Off' if settings.priority is None else 'Single'


def validated_changes(source, target, *, allow_accessories, experimental_rx=False, allow_reorder=False,
                      layout=()):
    """Reconstruct target from edited settings and check every resulting byte."""
    old, new = mobile(source), mobile(target)
    if old.data == new.data:
        return ()
    descriptions = []
    previous_buttons, desired_buttons = old.button_codes(), new.button_codes()
    for label, before, after in zip('ABC', previous_buttons, desired_buttons):
        if before != after:
            descriptions.append(f'Button {label}   {button_name(before)} → {button_name(after)}')
    if not new.talk_enabled:
        old.set_buttons(desired_buttons)
    if layout:
        maximum = old.capacity
        for operation, *positions in layout:
            if operation == 'insert':
                old.insert_channel(*positions)
                descriptions.append(f'Insert receive-only channel at {positions[0]}.')
            elif operation == 'duplicate':
                old.duplicate_channel(*positions)
                descriptions.append(f'Duplicate channel {positions[0]}.')
            elif operation == 'delete':
                old.delete_channel(*positions)
                descriptions.append(f'Delete channel {positions[0]}.')
            elif operation == 'move':
                old.move_channel(*positions)
                descriptions.append(f'Move channel {positions[0]} to {positions[1]}.')
            else:
                raise ValueError('Unrecognized channel layout edit.')
            if old.count > maximum:
                raise ValueError(f'The connected radio is configured for up to {maximum} channels.')
    original_order, new_order = old.alias_indices(), new.alias_indices()
    if old.count != new.count:
        raise ValueError('Live layout changes require replayable edits from the radio baseline.')
    reordered = (original_order != new_order and NO_ALIAS not in original_order
                 and len(set(original_order)) == old.count and set(original_order) == set(new_order))
    if reordered and not layout:
        if not allow_reorder:
            raise ValueError('Enable the same-count reorder option for this saved layout.')
        for destination, identifier in enumerate(new_order, 1):
            previous = original_order.index(identifier) + 1
            if previous != destination:
                descriptions.append(f'Channel {previous} moves to {destination}.')
            position = old.alias_indices().index(identifier) + 1
            if position != destination:
                old.move_channel(position, destination)
    original_systems, original_phones = old.section_bytes()
    desired_systems, desired_phones = new.section_bytes()
    if original_systems != desired_systems:
        previous, systems = old.dtmf_systems(), new.dtmf_systems()
        if len(previous) != len(systems):
            descriptions.append(f'DTMF/Phone systems   {len(previous)} → {len(systems)}')
        fields = (('access', 'Access code'), ('deaccess', 'Deaccess code'),
                  ('side_tone', 'Sidetone'), ('short_side_tone', 'Short sidetone'),
                  ('auto_monitor', 'Auto monitor'), ('honor_lockout', 'Honor busy channel lockout'),
                  ('duration', 'Tone duration'), ('interval', 'Tone interval'),
                  ('pretime', 'Pretime'), ('pause', 'Pause'))
        for slot, (before, after) in enumerate(zip(previous, systems), 1):
            descriptions.extend(f'DTMF system {slot} · {item}'
                                for item in setting_descriptions(before, after, fields))
        old.set_dtmf_systems(systems)
    for existing, revised in zip(old.rows(), new.rows()):
        if revised.experimental_rx:
            if existing.rx_hz != revised.rx_hz and not experimental_rx:
                raise ValueError('Experimental RX requires an explicit bench-mode write.')
            if existing.tx_hz is not None:
                raise ValueError('An experimental frequency requires an existing receive-only channel.')
            if old.talk_frequency(existing.number) != new.talk_frequency(revised.number):
                raise ValueError('The original in-band talkaround word must remain unchanged.')
            if existing.rx_hz != revised.rx_hz:
                talk = 'Talkaround word remains in band' if new.talk_enabled else 'Talkaround disabled'
                descriptions.append(f'Channel {revised.number} · Experimental RX. Primary TX disabled. {talk}.')
        for field, label in (('alias', 'Alias'), ('rx_hz', 'RX'), ('tx_hz', 'TX'),
                             ('rx_tone', 'RX tone'), ('tx_tone', 'TX tone'),
                             ('bandwidth', 'Bandwidth'), ('power', 'Power'),
                             ('busy_lockout', 'Busy channel lockout'), ('xpand', 'X-Pand'),
                             ('display', 'Display type'), ('receiver', 'Local/Distance'),
                             ('phone_system', 'DTMF/Phone system')):
            before, after = getattr(existing, field), getattr(revised, field)
            if before != after:
                if field.endswith('_hz'):
                    before, after = format_frequency(before), format_frequency(after)
                if field in ('busy_lockout', 'xpand'):
                    before, after = ('On' if value else 'Off' for value in (before, after))
                descriptions.append(f'Channel {existing.number} · {label}   {before} → {after}')
        old.set_channel(existing.number, alias=revised.alias,
                        rx_hz=revised.rx_hz, tx_hz=revised.tx_hz,
                        rx_tone=revised.rx_tone, tx_tone=revised.tx_tone,
                        bandwidth=revised.bandwidth, power=revised.power,
                        busy_lockout=revised.busy_lockout, xpand=revised.xpand, display=revised.display,
                        receiver=revised.receiver, phone_system=revised.phone_system,
                        experimental_rx=experimental_rx)
    if original_phones != desired_phones:
        previous, entries = old.phone_entries(), new.phone_entries()
        if len(previous) != len(entries):
            descriptions.append(f'Phone repertoire   {len(previous)} → {len(entries)} entries')
        fields = (('digits', 'Phone number'), ('display', 'LCD display'), ('alias_slot', 'Alias slot'))
        for slot, (before, after) in enumerate(zip(previous, entries), 1):
            descriptions.extend(f'Phone entry {slot} · {item}'
                                for item in setting_descriptions(before, after, fields))
        old.set_phone_entries(entries)
    old.set_buttons(desired_buttons)
    previous_general, desired_general = old.general_settings(), new.general_settings()
    if previous_general != desired_general:
        descriptions.extend(setting_descriptions(previous_general, desired_general,
            (('timeout', 'Time-out timer'), ('rekey_delay', 'Time-out rekey delay'),
             ('standard_mute', 'Unmute/mute AND/STD'), ('talkaround_csq', 'Talkaround carrier squelch'),
             ('amber_display', 'Amber display'), ('handset', 'Handset'))))
        old.set_general(desired_general)
    try:
        previous_scan, desired_scan = old.scan_settings(), new.scan_settings()
    except ValueError:
        pass  # Unrecognized scan modes can be preserved byte for byte.
    else:
        if previous_scan != desired_scan:
            for number in sorted(set(previous_scan.members) ^ set(desired_scan.members)):
                state = 'included' if number in desired_scan.members else 'excluded'
                descriptions.append(f'Scan list · Channel {number} {state}')
            if previous_scan.priority != desired_scan.priority:
                descriptions.append(f'Scan priority   {previous_scan.priority or "None"} → '
                                    f'{desired_scan.priority or "None"}')
            if previous_scan.dual != desired_scan.dual:
                descriptions.append(f'Scan priority mode   {priority_mode(previous_scan)} → '
                                    f'{priority_mode(desired_scan)}')
            if previous_scan.button != desired_scan.button:
                descriptions.append(f'Scan button   {previous_scan.button} → {desired_scan.button}')
            old.set_scan(desired_scan)
    previous_timing, desired_timing = old.scan_timing(), new.scan_timing()
    if previous_timing != desired_timing:
        descriptions.extend(setting_descriptions(previous_timing, desired_timing,
            (('hang', 'Scan hang time'), ('sample', 'Priority sampling'), ('talkback', 'Scan talkback'),
             ('active_tone', 'Active channel tone'), ('priority_tone', 'Priority channel tone'))))
        old.set_scan_timing(desired_timing)
    if allow_accessories:
        if any(old.data[index] != new.data[index] for index in (0x52, *PINS.values())):
            prior_mode, desired_mode = accessory_mode(old.data), accessory_mode(new.data)
            if prior_mode != desired_mode:
                descriptions.append(f'Accessory package   {prior_mode} → {desired_mode}')
            prior_pins, desired_pins = read_pins(old.data), read_pins(new.data)
            for number in PINS:
                before, after = prior_pins[number], desired_pins[number]
                if before != after:
                    descriptions.append(f'Pin {number}   {format_pin(before)} → {format_pin(after)}')
            store_pins(old.data, desired_mode, desired_pins)
        if (old.data[0x46] ^ new.data[0x46]) & 2:
            before = 'Unmuted / flat' if old.data[0x46] & 2 else 'Muted / de-emphasized'
            after = 'Unmuted / flat' if new.data[0x46] & 2 else 'Muted / de-emphasized'
            descriptions.append(f'RX audio   {before} → {after}')
            set_rx_audio(old.data, bool(new.data[0x46] & 2))
        before_audio, after_audio = old.accessory_audio(), new.accessory_audio()
        if before_audio != after_audio:
            descriptions.extend(setting_descriptions(before_audio, after_audio,
                (('delay', 'Accessory power-up delay'), ('external_mic', 'External microphone'),
                 ('post_limiter', 'TX flat audio bypass limiter'))))
            old.set_accessory_audio(after_audio)
    if old.data != new.data:
        raise ValueError('Configuration changes include bytes outside verified settings.')
    return tuple(descriptions)


def format_frequency(hz):
    return 'Receive only' if hz is None else f'{hz / 1_000_000:.6f} MHz'


def format_pin(pin):
    state = 'active high' if pin.high else 'active low'
    if pin.direction == 'Input':
        state += ', debounce ' + ('on' if pin.debounce else 'off')
    return f'{pin.function} ({pin.direction.lower()}, {state})'


def setting_descriptions(before, after, fields):
    def display(value, attribute):
        if value is None:
            return 'Off'
        if type(value) is bool:
            return 'On' if value else 'Off'
        if attribute == 'duration' and value == 0:
            return 'Continuous'
        if attribute in ('hang', 'sample', 'delay', 'duration', 'interval', 'pretime', 'pause'):
            return f'{value * 0.0165:.3f} s'
        if attribute == 'alias_slot':
            return value + 1
        return f'{value} s' if attribute == 'timeout' else value

    for attribute, label in fields:
        prior, desired = getattr(before, attribute), getattr(after, attribute)
        if prior != desired:
            yield f'{label}   {display(prior, attribute)} → {display(desired, attribute)}'


@dataclass(frozen=True)
class WritePlan:
    device: str
    before: bytes
    target: bytes
    changes: tuple[str, ...]
    backup: Path
    experimental_rx: bool = False
    allow_reorder: bool = False
    layout: tuple = ()


def prepare_write(device, edit_baseline, edited, directory, *, require_current=False,
                  experimental_rx=False, allow_reorder=False, layout=()):
    """Validate in-memory edits and reconcile the candidate with a fresh radio read."""
    edit_baseline, edited = (bytes(value[:SIZE]) for value in (edit_baseline, edited))
    if mobile(edit_baseline).profile.uhf:
        raise ValueError('UHF radio programming requires hardware verification. Archive editing is available.')
    validated_changes(edit_baseline, edited, allow_accessories=True, experimental_rx=experimental_rx,
                      allow_reorder=allow_reorder, layout=layout)
    if native_write.choose_port(device) != device:
        raise ValueError('Programming cable changed.')
    with native_write.open_port(device) as port:
        before = native_read.read_radio(port)
    backup = native_write.save_unique(directory, 'pre-write', before)
    mobile(before)
    if before[:10] != edit_baseline[:10]:
        raise ValueError('The connected radio serial number differs from this codeplug.')
    if require_current and before != edit_baseline:
        raise ValueError('The radio changed since the session began. Read it again before editing.')
    if layout and before != edit_baseline:
        raise ValueError('Read this radio before writing a changed channel layout.')
    # For a saved codeplug, only the differences that the live codec can reproduce are accepted.
    changes = validated_changes(before, edited, allow_accessories=True, experimental_rx=experimental_rx,
                                allow_reorder=allow_reorder, layout=layout)
    return WritePlan(device, before, edited, changes, backup, experimental_rx, allow_reorder, layout)


def program(plan, directory, confirm):
    """Write an explicitly authorized plan and verify a fresh full read."""
    if mobile(plan.before).profile.uhf:
        raise ValueError('UHF radio programming requires hardware verification.')
    changes = validated_changes(plan.before, plan.target, allow_accessories=True,
                                experimental_rx=plan.experimental_rx, allow_reorder=plan.allow_reorder,
                                layout=plan.layout)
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
    confirm('verify', plan)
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
