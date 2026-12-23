import argparse


def main():
    ap = argparse.ArgumentParser(prog='python -m crossword', description='Cryptic crossword solver and setter')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build-data', help='compile the word lists (needed once)')
    s = sub.add_parser('serve', help='run the web app')
    s.add_argument('--port', type=int, default=8080)
    c = sub.add_parser('solve', help='solve one clue')
    c.add_argument('clue', help='for example: "Spin broken shingle (7) e......"')
    a = ap.parse_args()
    if a.cmd == 'build-data':
        from .build_data import main as build
        build()
    elif a.cmd == 'serve':
        from .server import serve
        serve(a.port)
    else:
        from .clue import parse_clue
        from .engine import solve
        try:
            clue = parse_clue(a.clue)
        except ValueError as e:
            ap.error(str(e))
        for s in solve(clue, top=8):
            print(f'{s.confidence:5.0%}  {s.display.upper()}   ({s.kind}; definition: "{s.definition}")')
            for x in s.steps():
                print(f'         {x["clue"]} -> {x["out"]}  {x["how"]}' + (f' [{x["note"]}]' if x['note'] else ''))


if __name__ == '__main__':
    main()
