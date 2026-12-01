# SPDX-License-Identifier: GPL-3.0-only
"""Validate Studio against private archives supplied by the operator."""

import argparse
from pathlib import Path

from m1225 import MobileCodeplug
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', type=Path, required=True)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--native', type=Path)
    parser.add_argument('--rss4-samples', type=Path)
    args = parser.parse_args()
    verify_experiments(args.original, args.samples)
    if args.rss4_samples:
        verify_rss4(args.original, args.rss4_samples)
    if args.native:
        original = load(args.original)
        native = load(args.native)
        masked = validated_changes(original.data, native.data, allow_accessories=True)
        print(f'Native backup passed all checksums and exact change validation ({len(masked)} settings differ).')


if __name__ == '__main__':
    main()
