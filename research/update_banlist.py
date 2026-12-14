"""Update banlist.json from Master Duel Meta. Runs unattended in GitHub Actions.

Ban statuses come from Master Duel Meta only. Card ids and names are normalised
with research/cardinfo.json (run fetch_cards.py first). Decks and guides are not rewritten; only
their dataVersion moves so the app downloads the new limits.
"""
import collections, datetime, hashlib, json, pathlib, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = 'https://www.masterduelmeta.com/api/v1/'
PAGE = 'https://www.masterduelmeta.com/forbidden-limited-list'
STATUS = {'Forbidden': 'forbidden', 'Limited 1': 'limited', 'Limited 2': 'semi-limited'}
LIMIT = {'forbidden': 0, 'limited': 1, 'semi-limited': 2}


def get(path):
    request = urllib.request.Request(API + path, headers={'User-Agent': 'MDGuideFeed/1.0'})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.load(response)


def when(text):
    return datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))


def passcodes(cardinfo):
    """Any printed passcode, alternate art included -> the card's main id and name."""
    return {image['id']: (card['id'], card['name'])
            for card in cardinfo for image in card['card_images']}


def build_lists(cards, changes, now, lookup, known):
    """The list in effect at `now`, then one list per announced future batch."""
    state = {c['_id']: (c, c['banStatus']) for c in cards
             if c.get('banStatus') and not c.get('alternateArt')}
    batches = sorted((b for b in changes if b.get('date')), key=lambda b: when(b['date']))
    past = [b for b in batches if when(b['date']) <= now]
    future = [b for b in batches if when(b['date']) > now]

    def put(change, side):
        key = change['card']['_id']
        if not change.get(side):
            state.pop(key, None)
            return
        card = state[key][0] if key in state else lookup(key)
        state[key] = (card, change[side])

    def snapshot(batch):
        entries = {}
        for card, status in state.values():
            number = int(card['konamiID'])
            number, name = known.get(number, (number, card['name']))
            entries[number] = {'cardId': number, 'name': name, 'status': STATUS[status]}
        return {
            'version': 'MD-' + batch['date'][:10],
            'effectiveDate': batch['date'],
            'effectiveTimeConfirmed': False,
            'announcedDate': (batch.get('announced') or batch['date'])[:10],
            'sourceUrls': [PAGE],
            'fetchedAt': now.isoformat(timespec='seconds').replace('+00:00', 'Z'),
            'entries': [entries[key] for key in sorted(entries)],
        }

    # MDM may apply an announced change to banStatus early, so undo future batches first.
    for batch in reversed(future):
        for change in batch['changes']:
            put(change, 'from')
    lists = [snapshot(past[-1])]
    for batch in future:
        for change in batch['changes']:
            put(change, 'to')
        lists.append(snapshot(batch))
    return lists


def merge(old, new, now):
    """Keep history, replace lists whose limits changed, drop cancelled future lists."""
    def limits(item):
        return item['effectiveDate'][:10], {e['cardId']: e['status'] for e in item['entries']}

    pending = {item['version']: item for item in new}
    merged = []
    for item in old:
        update = pending.pop(item['version'], None)
        if update:
            merged.append(item if limits(item) == limits(update) else update)
        elif when(item['effectiveDate']) <= now:
            merged.append(item)
    return merged + list(pending.values())


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    read = lambda name: json.loads((ROOT / name).read_text(encoding='utf-8-sig'))
    manifest = read('manifest.json')
    data = {key: read(entry['url']) for key, entry in manifest['files'].items()}
    old = data['banlist']['lists']
    now = datetime.datetime.now(datetime.timezone.utc)
    known = passcodes(read('research/cardinfo.json')['data'])

    cards = get('cards?banStatus%5B%24exists%5D=true&limit=5000')
    changes = get('banlist-changes?sort=-date&limit=20')
    new = build_lists(cards, changes, now, lambda key: get('cards?_id=' + key)[0], known)

    # Nobody reviews the result, so refuse a response that looks truncated or wrong.
    previous = max((x for x in old if when(x['effectiveDate']) <= now),
                   key=lambda x: when(x['effectiveDate']))
    size = len(new[0]['entries'])
    if not max(100, 0.8 * len(previous['entries'])) <= size <= 500:
        sys.exit(f'Refusing to publish: {size} entries, previous list had {len(previous["entries"])}.')

    lists = merge(old, new, now)
    if lists == old:
        print('Banlist unchanged.')
        return

    version = manifest['dataVersion'] + 1
    data['banlist']['lists'] = lists
    for item in [manifest, *data.values()]:
        item['dataVersion'] = version
    manifest['generatedAt'] = now.isoformat(timespec='seconds').replace('+00:00', 'Z')

    def write(name, value):
        text = json.dumps(value, ensure_ascii=False, indent=2) + '\n'
        (ROOT / name).write_bytes(text.encode('utf-8'))

    for key, entry in manifest['files'].items():
        write(entry['url'], data[key])
        raw = (ROOT / entry['url']).read_bytes()
        entry.update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    write('manifest.json', manifest)

    print(f'dataVersion {version}; lists written: {", ".join(x["version"] for x in new)}.')
    cap = {e['cardId']: LIMIT[e['status']] for e in new[0]['entries']}
    for deck in data['decks']['decks']:
        copies = collections.Counter()
        for zone in ('coreCards', 'techCards', 'extraDeck'):
            for card in deck[zone]:
                copies[card['cardId']] += card['qty']
        over = [i for i, n in copies.items() if n > cap.get(i, 3)]
        if over:
            names = {e['cardId']: e['name'] for e in new[0]['entries']}
            print(f'Deck over limit: {deck["id"]}: {", ".join(names[i] for i in over)}')


if __name__ == '__main__':
    main()
