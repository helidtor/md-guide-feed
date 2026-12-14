"""Offline self-check for update_banlist.py."""
import datetime

from update_banlist import build_lists, merge, passcodes

NOW = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
card = lambda key, number, status=None, **extra: {
    '_id': key, 'konamiID': str(number), 'name': key, 'banStatus': status, **extra}
change = lambda key, **sides: {'card': {'_id': key}, **sides}

# 'b' already carries the status of a batch that is not in effect yet.
cards = [card('a', 1, 'Forbidden'), card('b', 2, 'Forbidden'),
         card('a-alt', 9, 'Forbidden', alternateArt=True)]
changes = [
    {'date': '2027-01-07T07:30:00.000Z', 'changes': [
        change('b', **{'from': 'Limited 1', 'to': 'Forbidden'}),
        change('c', to='Limited 2'), change('a', **{'from': 'Forbidden'})]},
    {'date': '2026-12-04T06:00:00.000Z', 'changes': []},
    {'changes': []},
]
current, upcoming = build_lists(
    cards, changes, NOW, lambda key: card(key, 3), {})
statuses = lambda item: {e['cardId']: e['status'] for e in item['entries']}
assert current['version'] == 'MD-2026-12-04'
assert statuses(current) == {1: 'forbidden', 2: 'limited'}
assert upcoming['version'] == 'MD-2027-01-07'
assert statuses(upcoming) == {2: 'forbidden', 3: 'semi-limited'}

# An alternate-art passcode is rewritten to the main card id and name.
known = passcodes([{'id': 7, 'name': '<A>', 'card_images': [{'id': 7}, {'id': 1}]}])
rewritten = build_lists(cards, changes[1:2], NOW, None, known)[0]['entries']
assert {'cardId': 7, 'name': '<A>', 'status': 'forbidden'} in rewritten

# Same limits keep the stored list; a cancelled future list is dropped.
stored = dict(current, fetchedAt='earlier')
cancelled = dict(upcoming, version='MD-2027-02-01', effectiveDate='2027-02-01T07:30:00Z')
assert merge([stored, cancelled], [current], NOW) == [stored]
assert merge([stored], [current, upcoming], NOW) == [stored, upcoming]
print('PASS: update_banlist')
