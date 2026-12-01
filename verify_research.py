# SPDX-License-Identifier: GPL-3.0-only
"""Validate Studio against private archives supplied by the operator."""

import argparse
from pathlib import Path

from m1225 import MobileCodeplug
from m1225_ls import conventional_channel, set_conventional_channel
from programming import apply_accessories, validated_changes
from radius_core import Archive

SIX_FREQUENCIES = (150_000_000, 150_025_000, 155_000_000, 155_025_000, 160_000_000, 160_025_000)


def load(path):
    return MobileCodeplug(Archive.load(path.read_bytes()))


def assert_payload(actual, expected, description):
    if actual.data[:640] != expected.data[:640]:
        mismatches = sum(a != b for a, b in zip(actual.data[:640], expected.data[:640]))
        raise ValueError(f'{description} differs in {mismatches} codeplug bytes.')


def verify_experiments(original_path, samples):
    original = load(original_path)
    if original.export() != original_path.read_bytes():
        raise ValueError('Untouched archive failed the exact encrypted round trip.')
    for name, changes in (
        ('RXchange.450', (158_150_000,)), ('RX158162', (158_162_500,)),
        ('RX158175', (158_175_000,)), ('FREQTEST', SIX_FREQUENCIES),
    ):
        actual = load(original_path)
        expected = load(samples / name)
        for channel, frequency in enumerate(changes, 1):
            actual.set_channel(channel, rx_hz=frequency)
            if expected.channel(channel).rx_hz != frequency:
                raise ValueError(f'Unexpected RX frequency in {name}, channel {channel}.')
        assert_payload(actual, expected, name)
    actual = load(samples / 'FREQTEST')
    expected = load(samples / 'TXTEST')
    for channel, frequency in enumerate(SIX_FREQUENCIES, 1):
        actual.set_channel(channel, tx_hz=frequency)
        if expected.channel(channel).tx_hz != frequency:
            raise ValueError(f'Unexpected TX frequency in channel {channel}.')
    assert_payload(actual, expected, 'TXTEST')
    for name, cos, audio in (
        ('AUDIOTES', 'null', 'flat'), ('COSPL', 'pl', 'muted'), ('COSCSQ', 'csq', 'muted'),
    ):
        actual = load(samples / 'TXTEST')
        apply_accessories(actual.data, cos, audio)
        assert_payload(actual, load(samples / name), name)
    actual = load(original_path)
    apply_accessories(actual.data, 'pl', 'muted')
    assert_payload(actual, load(samples / 'GATEWAY'), 'GATEWAY')
    print('Nine controlled archive payloads and the lossless archive round trip passed.')


def verify_rss4(original_path, samples):
    fixed_layout_samples = (
        'MABTN1', 'MBBTN1', 'MBHILO', 'MBLTEST', 'MBMON', 'MBPHONE', 'MBVOL', 'MBWTEST',
        'MCBTN1', 'MPRITEST', 'MPWTEST', 'MSCANTST', 'MSCN19', 'MSNOPRI', 'MSSCAN',
        'MSDUAL', 'MSCANOFF',
    )
    base = load(original_path)
    for name in fixed_layout_samples:
        actual = load(samples / f'{name}.450')
        if not validated_changes(base.data, actual.data, allow_accessories=True):
            raise ValueError(f'{name} did not change any verified setting.')
    no_talk = load(samples / 'MABTN1.450')
    for name, frequency in (('MSHIFT', 174_025_000), ('MSHIFTLO', 149_975_000)):
        actual = load(samples / f'{name}.450')
        if (actual.talk_enabled or actual.channel(7).rx_hz != frequency
                or actual.channel(7).tx_hz is not None):
            raise ValueError(f'{name} did not store the expected receive-only configuration.')
        validated_changes(no_talk.data, actual.data, allow_accessories=True, experimental_rx=True)
    capacity = load(samples / 'MCAP24.450')
    if capacity.capacity != 24 or base.capacity != 20:
        raise ValueError('Unexpected RSS capacity setting.')
    expected = load(samples / 'MDELTEST.450')
    base.delete_channel(7)
    # RSS retains position bits. Studio deliberately keeps scan membership with the moved channels.
    base.set_scan(expected.scan_settings())
    assert_payload(base, expected, 'MDELTEST')
    print(f'{len(fixed_layout_samples) + 4} original XP RSS archive experiments passed.')


def verify_signalling_and_uhf(samples):
    edits = (
        ('M869FZQ2', 'MLOCAL'), ('MABTN1', 'MDTMF'), ('MDTMF', 'MDTCFG'),
        ('MDTMF', 'MDTSIDE'), ('MDTMF', 'MDTSHORT'), ('MDTMF', 'MDTAUTO'),
        ('MDTMF', 'MDTOASS'), ('MDTMF', 'MPHONE1'), ('MDTOASS', 'MPHNALS'),
        ('MPHNALS', 'MPNUM1'),
    )
    for before, after in edits:
        source, target = (load(samples / f'{name}.450') for name in (before, after))
        if not validated_changes(source.data, target.data, allow_accessories=True):
            raise ValueError(f'{after} did not change a verified setting.')
    assert_payload(load(samples / 'MV07TEST.450'), load(samples / 'MV07RTRP.450'),
                   'Native archive resaved by original RSS')
    for name in ('MGENERIC.450', 'M34BASE.099', 'M44BASE.234'):
        path = samples / name
        if load(path).export() != path.read_bytes():
            raise ValueError(f'{name} did not survive the encrypted round trip.')
    uhf_edits = (
        ('MUHF1', 455_025_000, 460_025_000), ('MUHF2', 462_562_500, 467_562_500),
        ('MUHF3', 469_950_000, 450_050_000), ('MUHFREF0', 451_095_000, 451_395_000),
        ('MUHFREF1', 456_345_000, 452_445_000),
    )
    for name, rx_hz, tx_hz in uhf_edits:
        draft, expected = (load(samples / f'{stem}.234') for stem in ('M44BASE', name))
        draft.set_channel(1, rx_hz=rx_hz, tx_hz=tx_hz)
        assert_payload(draft, expected, name)
    draft = load(samples / 'M44BASE.234')
    draft.set_channel(1, alias='UHFBENCH', display='Alias')
    assert_payload(draft, load(samples / 'MUHFALS.234'), 'MUHFALS')
    small = load(samples / 'M34BASE.099')
    for slot in range(1, 4):
        small.duplicate_channel(slot)
    try:
        small.duplicate_channel(4)
    except ValueError as exc:
        if '1–4 records' not in str(exc):
            raise
    else:
        raise ValueError('The four-channel mobile accepted a fifth channel.')
    print('10 VHF edits, 6 UHF edits, the original RSS re-save and 3 encrypted round trips passed.')


def verify_ls_rss(samples):
    def archive(name):
        return Archive.load((samples / f'{name}.ARC').read_bytes())

    assert_payload(archive('MLSLIVE'), archive('MLSBASE'), 'LS archive re-saved by original RSS')
    assert_payload(archive('MLSGEN'), archive('MLSGENOK'), 'Studio-generated LS archive re-saved by original RSS')
    edits = tuple(('MLSBASE', name) for name in (
        'MLSRX1', 'MLSRX2', 'MLSRX3', 'MLSRX4', 'MLSRX5', 'MLSRX6', 'MLSRX7', 'MLSRX9',
        'MLSREF3', 'MLSREF5', 'MLSNAR', 'MLSTX1', 'MLSBCL', 'MLSXPAND', 'MLSSCAN',
        'MLSCSQ', 'MLSDPL',
    )) + (('MLSNAR', 'MLSWIDE'), ('MLSTX1', 'MLSBLANK'), ('MLSTX1', 'MLSTXPL'),
          ('MLSTXPL', 'MLSTXDPL'), ('MLSTXPL', 'MLSBLNPL'), ('MLSCSQ', 'MLSPL67'))
    fields = ('rx_hz', 'tx_hz', 'rx_tone', 'tx_tone', 'bandwidth', 'busy_lockout', 'xpand', 'scan_reply')
    for before, after in edits:
        source, target = archive(before), archive(after)
        channel = conventional_channel(target, 1)
        if source.data[:640] == target.data[:640]:
            raise ValueError(f'{after} did not change a verified conventional-channel setting.')
        set_conventional_channel(source, 1, **{field: getattr(channel, field) for field in fields})
        assert_payload(source, target, after)
    print(f'{len(edits)} LS conventional changes and the exact LS RSS re-save passed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', type=Path, required=True)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--native', type=Path)
    parser.add_argument('--rss4-samples', type=Path)
    parser.add_argument('--rss-v08-samples', type=Path)
    parser.add_argument('--rss-ls-samples', type=Path)
    args = parser.parse_args()
    verify_experiments(args.original, args.samples)
    if args.rss4_samples:
        verify_rss4(args.original, args.rss4_samples)
    if args.rss_v08_samples:
        verify_signalling_and_uhf(args.rss_v08_samples)
    if args.rss_ls_samples:
        verify_ls_rss(args.rss_ls_samples)
    if args.native:
        original = load(args.original)
        native = load(args.native)
        masked = validated_changes(original.data, native.data, allow_accessories=True)
        print(f'Native backup passed all checksums and exact change validation ({len(masked)} settings differ).')


if __name__ == '__main__':
    main()
