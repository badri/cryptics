"""Download George Ho's dataset of British cryptic clues (https://cryptics.georgeho.org),
published under the Open Database License. The big clue table comes from its Hugging Face
copy, because the original is one person's server and cuts long downloads short.

    python tools/fetch_clues.py      # about 660,000 clues, 125 MB
"""
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'data' / 'harvest'
SITE = 'https://cryptics.georgeho.org/data/{}.csv?_stream=on&_size=max'
TABLES = {'indicators': SITE.format('indicators'),
          'charades': SITE.format('charades'),
          'clues': 'https://huggingface.co/datasets/jeggers/crosswords/resolve/main/crosswords.csv'}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for table, url in TABLES.items():
        path = OUT / f'{table}.csv'
        if path.exists():
            continue
        part = path.with_suffix('.part')
        request = urllib.request.Request(url, headers={'User-Agent': 'cryptic-crossword-tools/0.1'})
        with urllib.request.urlopen(request, timeout=300) as r, open(part, 'wb') as f:
            while chunk := r.read(1 << 16):
                f.write(chunk)
            size = r.headers.get('Content-Length')
        if size and part.stat().st_size != int(size):
            raise SystemExit(f'{table}: the download was cut short. Try again')
        if b'OperationalError' in part.read_bytes()[-2000:]:
            raise SystemExit(f'{table}: the server stopped early. Try again later')
        part.replace(path)
        print(path, path.stat().st_size, flush=True)


if __name__ == '__main__':
    main()
