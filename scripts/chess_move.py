"""Open chess on the profile: anyone plays the next move, and everyone shares one game.

A visitor clicks a move in the README, GitHub opens an issue titled
"Chess: Move E2 to E4", and the workflow in .github/workflows/chess.yml runs
this script. It plays every open move issue, oldest first, then redraws the
board and the README. The idea and the issue titles come from marcizhu's profile
(github.com/marcizhu/marcizhu, MIT licence).

python scripts/chess_move.py           # in the workflow: reads open issues with gh
python scripts/chess_move.py --redraw  # redraws the board and README from the saved game
python scripts/chess_move.py --try "Chess: Move E2 to E4" @someone   # local test, no GitHub
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urlencode

import chess
import chess.pgn
import chess.svg

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "chess" / "game.pgn"
ARCHIVE = ROOT / "chess" / "games"
ASSETS = ROOT / "assets"
README = ROOT / "README.md"
REPO = os.environ.get("GITHUB_REPOSITORY", "glebstarchikov/glebstarchikov")
OWNER = REPO.split("/")[0]

MOVE = re.compile(r"^chess: move ([a-h][1-8]) to ([a-h][1-8])$", re.I)
NEW_GAME = re.compile(r"^chess: start new game$", re.I)
PIECES = {chess.KING: "King", chess.QUEEN: "Queen", chess.ROOK: "Rook",
          chess.BISHOP: "Bishop", chess.KNIGHT: "Knight", chess.PAWN: "Pawn"}

# The board in the brand's greys (glebstarchikov.nl DESIGN.md): no accent colour.
# The last move is marked one grey darker. The margin is see-through, so the board
# sits on GitHub's page in either theme, and the letters and numbers are the site's
# secondary grey, readable on white and on GitHub's dark page.
COLORS = {
    "square light": "#f5f5f5",
    "square dark": "#a3a3a3",
    "square light lastmove": "#d4d4d4",
    "square dark lastmove": "#737373",
    "margin": "#ffffff00",
    "coord": "#8a8a8a",
}


# The saved game ---------------------------------------------------------------

def load() -> chess.pgn.Game:
    if GAME.exists():
        with GAME.open() as f:
            game = chess.pgn.read_game(f)
        if game is not None:
            return game
    return fresh()


def fresh() -> chess.pgn.Game:
    game = chess.pgn.Game()
    game.headers["Event"] = "Open chess on github.com/" + OWNER
    game.headers["Site"] = "https://github.com/" + REPO
    game.headers["Date"] = datetime.now(timezone.utc).strftime("%Y.%m.%d")
    for key in ("Round", "White", "Black"):
        game.headers[key] = "?" if key == "Round" else "Everyone"
    return game


def save(game: chess.pgn.Game) -> None:
    GAME.parent.mkdir(parents=True, exist_ok=True)
    GAME.write_text(str(game) + "\n")


def moves_with_players(game: chess.pgn.Game) -> List[Tuple[chess.Move, str]]:
    """Every move so far, with the player who made it (kept as the move's comment)."""
    return [(node.move, node.comment) for node in game.mainline()]


# Playing one issue ------------------------------------------------------------

def play(game: chess.pgn.Game, title: str, player: str) -> Tuple[chess.pgn.Game, str, bool]:
    """Plays one issue. Returns the game, the reply for the issue, and whether it was played."""
    board = game.end().board()
    title = title.strip()

    if NEW_GAME.match(title):
        if board.move_stack and player.lower() != "@" + OWNER.lower():
            return game, f"{player}, a game is still going, so only @{OWNER} can start a new one. Make a move instead!", False
        return fresh(), f"{player} started a new game. White to move.", True

    m = MOVE.match(title)
    if not m:
        return game, f"{player}, I could not read a move in this title. Use the links in the README: they fill it in for you.", False

    uci = (m.group(1) + m.group(2)).lower()
    move = chess.Move.from_uci(uci)
    # A pawn reaching the last row becomes a queen.
    if chess.Move.from_uci(uci + "q") in board.legal_moves:
        move = chess.Move.from_uci(uci + "q")
    if move not in board.legal_moves:
        return game, f"{player}, {m.group(1).upper()} to {m.group(2).upper()} is not a legal move for {side(board)} right now. Someone may have moved first: pick again from the README.", False

    played = moves_with_players(game)
    if played and played[-1][1].lower() == player.lower():
        return game, f"{player}, you made the last move, so let someone else answer it. Ask a friend!", False

    capture = board.is_capture(move)
    game.end().add_main_variation(move, comment=player)
    board.push(move)
    reply = f"{player} played {m.group(1).upper()} to {m.group(2).upper()}" + (", and took a piece" if capture else "") + "."
    if board.is_game_over():
        reply += " " + result_line(board)
    else:
        reply += f" {side(board).capitalize()} to move next."
    return game, reply, True


def side(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


def result_line(board: chess.Board) -> str:
    outcome = board.outcome()
    if outcome is None:
        return ""
    if outcome.winner is None:
        return "The game is a draw. A new game starts now."
    return ("White" if outcome.winner == chess.WHITE else "Black") + " wins by checkmate. A new game starts now."


def finish_if_over(game: chess.pgn.Game) -> chess.pgn.Game:
    """A finished game is kept in chess/games, and a new one starts."""
    board = game.end().board()
    if not board.is_game_over():
        return game
    game.headers["Result"] = board.result()
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    (ARCHIVE / datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S.pgn")).write_text(str(game) + "\n")
    return fresh()


# Drawing ----------------------------------------------------------------------

def issue_link(title: str) -> str:
    body = "Press Create. The title is your move, so leave it as it is."
    return f"https://github.com/{REPO}/issues/new?" + urlencode({"title": title, "body": body})


def moves_table(board: chess.Board) -> str:
    by_piece = {}
    for move in board.legal_moves:
        by_piece.setdefault(move.from_square, set()).add(move.to_square)
    rows = ["| Piece | Move it to |", "| :-- | :-- |"]
    order = sorted(by_piece, key=lambda sq: (list(PIECES).index(board.piece_type_at(sq)), chess.square_file(sq), chess.square_rank(sq)))
    for sq in order:
        name = f"{PIECES[board.piece_type_at(sq)]} {chess.square_name(sq)}"
        links = []
        for to in sorted(by_piece[sq]):
            title = f"Chess: Move {chess.square_name(sq).upper()} to {chess.square_name(to).upper()}"
            links.append(f"[{chess.square_name(to)}]({issue_link(title)})")
        rows.append(f"| {name} | {' '.join(links)} |")
    return "\n".join(rows)


def last_moves(game: chess.pgn.Game, n: int = 5) -> str:
    played = moves_with_players(game)[-n:]
    if not played:
        return "No moves yet: the first one is yours."
    items = []
    for move, player in reversed(played):
        handle = player.lstrip("@")
        items.append(f"{chess.square_name(move.from_square)} to {chess.square_name(move.to_square)} by [@{handle}](https://github.com/{handle})")
    return "Last moves: " + ", ".join(items) + "."


def draw(game: chess.pgn.Game) -> None:
    board = game.end().board()
    last = board.peek() if board.move_stack else None
    check = board.king(board.turn) if board.is_check() else None
    svg = chess.svg.board(board, lastmove=last, check=check, size=400, coordinates=True, colors=COLORS)
    # GitHub's file server keeps a file for up to five minutes and ignores anything after
    # a "?" in its address, so a board under one name would show the position before the
    # last move beside the new list of moves. Each position gets a file of its own instead,
    # and the one before it is deleted. The name comes from the position and the game, so a
    # refused move, which changes nothing, leaves the same file and nothing to commit.
    games = len(list(ARCHIVE.glob("*.pgn"))) if ARCHIVE.exists() else 0
    key = f"{board.fen()} {game.headers.get('Date', '')} {games}"
    name = f"board-{hashlib.sha1(key.encode()).hexdigest()[:10]}.svg"
    ASSETS.mkdir(parents=True, exist_ok=True)
    for old in ASSETS.glob("board*.svg"):
        if old.name != name:
            old.unlink()
    (ASSETS / name).write_text(svg)

    turn = side(board).capitalize()
    number = board.fullmove_number
    check_note = " The king is in check." if board.is_check() else ""
    # The folder exists once a game has finished; until then a link to it would lead nowhere.
    kept = 'Finished games are kept in <a href="chess/games">chess/games</a>. ' if ARCHIVE.exists() else ""
    src = "assets/" + name
    README.write_text(f"""<p align="center"><img src="{src}" width="400" alt="The shared chess game on this profile, {side(board)} to move"></p>

**Open chess.** Anyone can make the next move, and everyone shares one game.

**{turn} to move**, move {number}.{check_note} Pick a piece and a square below. GitHub opens an issue with your move: press Create, and the board moves within a minute.

{moves_table(board)}

{last_moves(game)}

<sub>The moves are played by <a href="scripts/chess_move.py">scripts/chess_move.py</a>, after <a href="https://github.com/marcizhu/marcizhu">marcizhu's README chess</a>. {kept}More about me on <a href="https://glebstarchikov.nl">glebstarchikov.nl</a>.</sub>
""")


# GitHub -----------------------------------------------------------------------

def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def open_move_issues() -> List[dict]:
    """Every open issue whose title starts with "Chess:", oldest first. A run plays all of
    them, so a move whose own run GitHub skipped (only one waits at a time) is not lost."""
    issues = json.loads(gh("api", f"repos/{REPO}/issues?state=open&per_page=100&sort=created&direction=asc"))
    return [i for i in issues if "pull_request" not in i and i["title"].lower().startswith("chess:")]


def main() -> None:
    if "--redraw" in sys.argv:
        game = load()
        save(game)
        draw(game)
        return
    if "--try" in sys.argv:
        i = sys.argv.index("--try")
        game, reply, ok = play(load(), sys.argv[i + 1], sys.argv[i + 2])
        print(("PLAYED: " if ok else "REFUSED: ") + reply)
        save(finish_if_over(game) if ok else game)
        draw(load())
        return

    game = load()
    for issue in open_move_issues():
        player = "@" + issue["user"]["login"]
        game, reply, ok = play(game, issue["title"], player)
        if ok:
            game = finish_if_over(game)
        gh("issue", "comment", str(issue["number"]), "--repo", REPO, "--body", reply)
        gh("issue", "close", str(issue["number"]), "--repo", REPO, "--reason", "completed" if ok else "not planned")
        print(("played" if ok else "refused"), issue["number"], issue["title"], player)
    save(game)
    draw(game)


if __name__ == "__main__":
    main()
