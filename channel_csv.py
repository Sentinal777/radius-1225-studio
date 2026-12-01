# SPDX-License-Identifier: GPL-3.0-only
"""Frequency and alias exchange using explicit channel locations."""

import csv

from m1225 import MobileCodeplug, UNSET
from radius_core import Archive, mhz_to_hz

COLUMNS = ('Location', 'Name', 'Frequency', 'Duplex', 'Offset', 'TXFrequency', 'Tone',
           'rToneFreq', 'cToneFreq', 'DtcsCode', 'DtcsPolarity', 'RxDtcsCode', 'CrossMode', 'Mode')


def tone_type(value):
    if value == 'None':
        return ''
    if value == 'Unsupported':
        raise ValueError('A channel contains a tone that cannot be exported to CSV.')
    return 'DTCS' if value.startswith('D') else 'Tone'


def tone_columns(tx, rx):
    tx_kind, rx_kind = tone_type(tx), tone_type(rx)
    mode = 'Cross' if tx_kind or rx_kind else ''
    if tx_kind == 'Tone' and not rx_kind:
        mode = 'Tone'
    elif tx_kind == rx_kind == 'Tone' and tx == rx:
        mode = 'TSQL'
    elif tx_kind == rx_kind == 'DTCS' and tx[1:4] == rx[1:4]:
        mode = 'DTCS'
    return {
        'Tone': mode,
        'rToneFreq': tx if tx_kind == 'Tone' else '88.5',
        'cToneFreq': rx if rx_kind == 'Tone' else '88.5',
        'DtcsCode': tx[1:4] if tx_kind == 'DTCS' else '023',
        'DtcsPolarity': ''.join('R' if kind == 'DTCS' and value.endswith('I') else 'N'
                                for kind, value in ((tx_kind, tx), (rx_kind, rx))),
        'RxDtcsCode': rx[1:4] if rx_kind == 'DTCS' else '023',
        'CrossMode': f'{tx_kind}->{rx_kind}' if mode == 'Cross' else 'Tone->Tone',
    }


def parse_tones(row):
    if 'Tone' not in row:
        return UNSET, UNSET
    mode = (row.get('Tone') or '').strip()
    tx_ctcss = (row.get('rToneFreq') or '').strip()
    rx_ctcss = (row.get('cToneFreq') or '').strip()
    polarity = (row.get('DtcsPolarity') or 'NN').strip().upper()
    if polarity not in ('NN', 'NR', 'RN', 'RR'):
        raise ValueError('Invalid DCS polarity.')

    def digital(field, direction):
        code = row.get(field) or row.get('DtcsCode') or ''
        return f'D{int(code):03d}{"I" if polarity[direction] == "R" else "N"}'

    if mode == '':
        return 'None', 'None'
    if mode == 'Tone' and tx_ctcss:
        return tx_ctcss, 'None'
    if mode == 'TSQL' and rx_ctcss:
        return rx_ctcss, rx_ctcss
    if mode == 'DTCS':
        return digital('DtcsCode', 0), digital('DtcsCode', 1)
    if mode == 'Cross':
        tx, separator, rx = (row.get('CrossMode') or '').partition('->')
        tx_values = {'': 'None', 'Tone': tx_ctcss}
        rx_values = {'': 'None', 'Tone': rx_ctcss}
        if tx == 'DTCS':
            tx_values['DTCS'] = digital('DtcsCode', 0)
        if rx == 'DTCS':
            rx_values['DTCS'] = digital('RxDtcsCode', 1)
        if separator and tx_values.get(tx) and rx_values.get(rx):
            return tx_values[tx], rx_values[rx]
    raise ValueError('Missing or unsupported CHIRP tone settings.')



def export_channels(rows, file):
    writer = csv.DictWriter(file, fieldnames=COLUMNS)
    writer.writeheader()
    for row in rows:
        tx = row.tx_hz
        split = tx is not None and tx != row.rx_hz
        writer.writerow({
            'Location': row.number,
            'Name': row.alias,
            'Frequency': f'{row.rx_hz / 1_000_000:.6f}',
            'Duplex': 'off' if tx is None else 'split' if split else '',
            'Offset': f'{tx / 1_000_000:.6f}' if split else '0.000000',
            'TXFrequency': '' if tx is None else f'{tx / 1_000_000:.6f}',
            **tone_columns(row.tx_tone, row.rx_tone),
            'Mode': 'NFM' if row.bandwidth == 'Narrow' else 'FM',
        })


def parse_tx(row, receive):
    duplex = (row.get('Duplex') or '').strip().lower()
    direct = (row.get('TXFrequency') or '').strip()
    offset = (row.get('Offset') or '').strip()
    if duplex not in ('', 'off', 'split', '+', '-'):
        raise ValueError(f'Unsupported Duplex value {duplex!r}.')
    if not duplex and direct:
        return mhz_to_hz(direct)
    transmit = receive
    if duplex == 'off':
        transmit = None
    elif duplex == 'split':
        transmit = mhz_to_hz(offset or direct)
    elif duplex in ('+', '-'):
        delta = mhz_to_hz(offset)
        transmit = receive + (delta if duplex == '+' else -delta)
    if direct and mhz_to_hz(direct) != transmit:
        raise ValueError('TXFrequency conflicts with Duplex and Offset.')
    return transmit


def import_channels(codeplug, file):
    """Apply a frequency/alias CSV transaction; invalid rows leave edits intact."""
    candidate = MobileCodeplug(Archive.load(codeplug.export()))
    reader = csv.DictReader(file)
    if reader.fieldnames is None or not {'Location', 'Frequency'} <= set(reader.fieldnames):
        raise ValueError('CSV needs Location and Frequency columns.')
    if len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError('CSV contains duplicate column names.')
    seen = set()
    for row in reader:
        try:
            if None in row or row['Location'] is None or row['Frequency'] is None:
                raise ValueError('Invalid number of columns.')
            location = int(row['Location'])
            if location in seen:
                raise ValueError('Duplicate channel location.')
            modes = {'FM': 'Wide', 'NFM': 'Narrow', '': UNSET}
            mode = (row.get('Mode') or '').strip().upper()
            if mode not in modes:
                raise ValueError('Channel CSV mode accepts FM and NFM.')
            receive = mhz_to_hz(row['Frequency'])
            transmit = parse_tx(row, receive)
            tx_tone, rx_tone = parse_tones(row)
            candidate.set_channel(location, alias=row.get('Name', UNSET), rx_hz=receive,
                                  tx_hz=transmit, rx_tone=rx_tone, tx_tone=tx_tone, bandwidth=modes[mode])
            seen.add(location)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f'CSV row {reader.line_num}. {exc}') from exc
    if not seen:
        raise ValueError('CSV contains no channels.')
    candidate.validate()
    codeplug.data[:] = candidate.data
    return len(seen)
