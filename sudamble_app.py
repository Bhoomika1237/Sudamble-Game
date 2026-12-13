"""
SUDAMBLE: SUDOKU + SCRAMBLE  -  Solara user interface
=====================================================

Run with:

    solara run sudamble_app.py

`sudamble_model.py` (the Mesa model + A* solver) must be in the same folder.
"""

import os
import sys
import time

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
except NameError:  # __file__ is not defined in some notebook setups
    pass

import solara

from sudamble_model import LEVELS, SudambleModel


# ============================================================
# 1. LOOK & FEEL
# ============================================================

TILE = "min(46px, 9.4vw)"          # tile size (shrinks on small screens)
AI_MOVE_DELAY = 0.35               # seconds between animated AI moves

COLOR_FIXED = ("#cbd5e1", "#1e293b")      # (background, text)
COLOR_OK = ("#bbf7d0", "#14532d")
COLOR_CONFLICT = ("#fed7aa", "#7c2d12")
COLOR_SELECTED = ("#ef4444", "#ffffff")
SELECT_BORDER = "3px solid #2563eb"
NEIGHBOUR_BORDER = "2px dashed #2563eb"

MESSAGE_COLORS = {
    "info": ("#dbeafe", "#1e3a8a"),
    "warn": ("#fef3c7", "#92400e"),
    "success": ("#dcfce7", "#166534"),
}

PAGE_CSS = """
.sudamble-title { font-size: 2rem; font-weight: 800; letter-spacing: -0.5px; margin: 0; }
.sudamble-sub   { opacity: 0.7; margin: 2px 0 0 0; text-align: center; }

@media (max-width: 700px) {
    .sudamble-title { font-size: 1.75rem; }
}
"""


# ============================================================
# 2. GAME SESSION (plain Python, one per browser session)
# ============================================================

class GameSession:
    """Holds the Mesa model plus the small bits of UI state."""

    def __init__(self, level="Easy"):
        self.new_game(level)

    def new_game(self, level):
        self.level = level
        self.model = SudambleModel(level)
        self.selected = None
        self.ai_running = False
        self.render_version = 0
        self.manual_history = []
        self.message = (
            f"New {level} puzzle ready. Select a movable tile, "
            f"then select its neighbour.",
            "info",
        )

    # ---- manual play -------------------------------------------------

    def click(self, index):
        model = self.model

        if model.completed or self.ai_running:
            return

        if model.cells[index].fixed:
            self.message = ("Fixed tiles cannot be moved.", "warn")
            return

        if self.selected is None:
            self.selected = index
            self.message = (
                f"Selected row {index // 9 + 1}, column {index % 9 + 1}. "
                f"Select a highlighted neighbour.",
                "info",
            )
            return

        if self.selected == index:
            self.selected = None
            self.message = ("Selection cleared.", "info")
            return

        pair = tuple(sorted((self.selected, index)))

        if pair not in model.legal_pair_set:
            # Not a legal swap: move the selection to the new tile instead.
            self.selected = index
            self.message = (
                "Those tiles cannot be swapped (they must be adjacent, "
                "movable and in the same 3x3 box).",
                "warn",
            )
            return

        # Perform the swap only after the model confirms that the pair is legal.
        # Clearing the selection only after a successful swap prevents the UI
        # from getting out of sync with the actual board state.
        first_index = self.selected
        swapped = model.swap_indices(first_index, index, source="manual")

        if not swapped:
            self.message = ("That swap is no longer available. Select again.", "warn")
            self.selected = None
            return

        self.selected = None
        self.manual_history.append((first_index, index))

        self.render_version += 1

        if model.check_completion(by_ai=False):
            self.message = ("Puzzle completed!", "success")
        else:
            self.message = ("Swap completed.", "info")

    # ---- undo --------------------------------------------------------

    def undo(self):
        """Undo the most recent manual swap."""
        model = self.model

        if self.ai_running or not self.manual_history:
            return False

        i, j = self.manual_history.pop()
        value_i = model.cells[i].value
        value_j = model.cells[j].value

        # A swap is its own inverse.
        model._swap_values(i, j)

        if model.move_history:
            last_move = tuple(model.move_history[-1])
            if last_move == (i, j) or last_move == (j, i):
                model.move_history.pop()

        model.manual_steps = max(0, model.manual_steps - 1)
        model.path_cost = max(0, model.path_cost - value_i - value_j)
        model.completed = False
        model.completed_by_ai = False
        model.stars = None
        model.rating_text = ""

        self.selected = None
        self.render_version += 1
        self.message = ("Last move undone.", "info")
        return True

    # ---- AI play -----------------------------------------------------

    def start_ai(self):
        if self.model.completed or self.ai_running:
            return False
        self.selected = None
        self.manual_history.clear()
        self.ai_running = True
        self.message = ("A* AI is searching...", "info")
        return True


# ============================================================
# 3. SMALL UI PIECES
# ============================================================

@solara.component
def Tile(index, value, kind, selected, hinted, on_click):
    """One board tile. kind is 'fixed', 'ok' or 'conflict'."""

    if selected:
        bg, fg = COLOR_SELECTED
    elif kind == "fixed":
        bg, fg = COLOR_FIXED
    elif kind == "conflict":
        bg, fg = COLOR_CONFLICT
    else:
        bg, fg = COLOR_OK

    if selected:
        border = SELECT_BORDER
    elif hinted:
        border = NEIGHBOUR_BORDER
    else:
        border = "2px solid transparent"

    weight = 800 if kind == "fixed" else 600

    style = (
        f"min-width:0 !important; width:{TILE}; height:{TILE}; "
        f"padding:0 !important; font-size:min(20px, 4.6vw); "
        f"font-weight:{weight}; text-transform:none; letter-spacing:0; "
        f"background-color:{bg} !important; color:{fg} !important; "
        f"border:{border}; border-radius:10px; box-shadow:none; "
        f"display:flex; align-items:center; justify-content:center; "
        f"box-sizing:border-box;"
    )

    solara.Button(
        label=str(value),
        on_click=lambda *_: on_click(index),
        style=style,
    )


@solara.component
def Board(values, fixed_indices, legal_pairs, selected, on_tile_click):
    # Receive immutable board data from Page so Reacton/Solara sees a new prop
    # whenever a tile value changes. This avoids stale mutable-model rendering.

    hinted = set()
    if selected is not None:
        for a, b in legal_pairs:
            if a == selected:
                hinted.add(b)
            elif b == selected:
                hinted.add(a)

    outer = (
        "display:grid; grid-template-columns:repeat(3, auto); "
        "gap:8px; padding:4px; width:max-content; max-width:100%; "
        "margin:0 auto; justify-content:center; box-sizing:border-box;"
    )

    with solara.Div(style=outer):
        for br in range(3):
            for bc in range(3):

                shade = 0.16 if (br + bc) % 2 == 0 else 0.08
                box_style = (
                    f"display:grid; grid-template-columns:repeat(3, {TILE}); "
                    f"gap:4px; padding:6px; border-radius:14px; "
                    f"background:rgba(100,116,139,{shade}); box-sizing:border-box;"
                )

                with solara.Div(style=box_style):
                    for r in range(br * 3, br * 3 + 3):
                        for c in range(bc * 3, bc * 3 + 3):
                            i = r * 9 + c
                            value = values[i]
                            fixed = i in fixed_indices

                            # Validate against the immutable values snapshot.
                            row = i // 9
                            col = i % 9
                            br0 = (row // 3) * 3
                            bc0 = (col // 3) * 3
                            row_values = values[row * 9:(row + 1) * 9]
                            col_values = tuple(values[r * 9 + col] for r in range(9))
                            box_values = tuple(
                                values[r * 9 + c]
                                for r in range(br0, br0 + 3)
                                for c in range(bc0, bc0 + 3)
                            )
                            valid = (
                                row_values.count(value) == 1
                                and col_values.count(value) == 1
                                and box_values.count(value) == 1
                            )

                            if fixed:
                                kind = "fixed"
                            elif valid:
                                kind = "ok"
                            else:
                                kind = "conflict"

                            # Include the current value/state in the key.
                            # This forces Solara/React to replace the visual tile
                            # when a swap changes its value, making every swap
                            # immediately visible instead of leaving the old
                            # button rendered on screen.
                            Tile(
                                index=i,
                                value=value,
                                kind=kind,
                                selected=(selected == i),
                                hinted=(i in hinted),
                                on_click=on_tile_click,
                            ).key(
                                f"tile-{i}-{value}-{kind}-"                                f"{int(selected == i)}-{int(i in hinted)}"
                            )


@solara.component
def StatCard(label, value):
    style = (
        "flex:1 1 90px; min-width:90px; text-align:center; padding:8px 10px; "
        "border-radius:12px; background:rgba(100,116,139,0.14);"
    )
    with solara.Div(style=style):
        solara.Div(
            children=[str(value)],
            style="font-size:1.5rem; font-weight:800; line-height:1.2;",
        )
        solara.Div(
            children=[label],
            style="font-size:0.75rem; opacity:0.7; text-transform:uppercase; "
                  "letter-spacing:0.5px;",
        )


@solara.component
def LegendDot(color, label):
    with solara.Div(style="display:flex; align-items:center; gap:6px;"):
        solara.Div(
            style=(
                f"width:14px; height:14px; border-radius:4px; "
                f"background:{color}; border:1px solid rgba(0,0,0,0.25);"
            )
        )
        solara.Div(children=[label], style="font-size:0.85rem;")


@solara.component
def MessageBar(text, tone):
    bg, fg = MESSAGE_COLORS.get(tone, MESSAGE_COLORS["info"])
    solara.Div(
        children=[text],
        style=(
            f"background:{bg}; color:{fg}; padding:10px 16px; "
            f"border-radius:12px; font-weight:600; text-align:center; "
            f"max-width:520px;"
        ),
    )


@solara.component
def ResultPanel(model):
    """Shown when the puzzle is complete."""

    style = (
        "text-align:center; padding:16px 20px; border-radius:16px; "
        "background:rgba(34,197,94,0.15); max-width:520px;"
    )

    with solara.Div(style=style):
        solara.Div(
            children=["🎉 Puzzle completed!"],
            style="font-size:1.4rem; font-weight:800;",
        )

        if model.completed_by_ai:
            solara.Div(
                children=["Solved by the AI solver. No player rating awarded."],
                style="margin-top:6px;",
            )
        elif model.stars is not None:
            stars = "⭐" * model.stars + "☆" * (5 - model.stars)
            solara.Div(
                children=[stars],
                style="font-size:1.8rem; margin-top:6px;",
            )
            solara.Div(
                children=[model.rating_text],
                style="opacity:0.8; margin-top:4px;",
            )
        else:
            solara.Div(
                children=[model.rating_text or "Rating unavailable."],
                style="margin-top:6px;",
            )


# ============================================================
# 4. MAIN PAGE
# ============================================================

@solara.component
def Page():

    session = solara.use_memo(lambda: GameSession("Easy"), [])
    _tick, set_tick = solara.use_state(0)
    ai_run, set_ai_run = solara.use_state(0)

    def refresh():
        set_tick(lambda t: t + 1)

    # ---- AI animation runs in a background thread -------------------

    def run_ai(cancel=None):

        if ai_run == 0 or not session.ai_running:
            return

        model = session.model

        try:
            path, method = model.plan_ai_solution()

            if method == "A*":
                session.message = (
                    f"AI found a {len(path)}-move solution. Watch it go...",
                    "info",
                )
            else:
                session.message = (
                    "A* reached its search limit, so a legal recovery "
                    "sequence is being used instead.",
                    "warn",
                )
            refresh()

            for i, j in path:
                time.sleep(AI_MOVE_DELAY)

                # Stop if the player started a new puzzle meanwhile.
                if session.model is not model:
                    return
                if cancel is not None and cancel.is_set():
                    return

                swapped = model.swap_indices(i, j, source="ai")
                if not swapped:
                    session.message = (
                        "AI stopped because a planned swap was no longer legal.",
                        "warn",
                    )
                    refresh()
                    return

                refresh()

            if session.model is model:
                model.check_completion(by_ai=True)
                if model.completed:
                    session.message = (
                        f"AI solved the puzzle in {len(path)} moves.",
                        "success",
                    )
                else:
                    session.message = (
                        "The AI stopped before reaching zero conflicts.",
                        "warn",
                    )
        except Exception as exc:  # keep the UI alive no matter what
            session.message = (f"AI error: {exc}", "warn")
        finally:
            if session.model is model:
                session.ai_running = False
            refresh()

    solara.use_thread(run_ai, dependencies=[ai_run], intrusive_cancel=False)

    # ---- event handlers ----------------------------------------------

    def on_tile_click(index):
        session.click(index)
        refresh()

    def on_level_change(level):
        session.new_game(level)
        refresh()

    def on_new_puzzle(*_):
        session.new_game(session.level)
        refresh()

    def on_undo(*_):
        if session.undo():
            refresh()

    def on_ai_solve(*_):
        if session.start_ai():
            refresh()
            set_ai_run(lambda n: n + 1)

    # ---- layout ----------------------------------------------------------

    model = session.model
    busy = session.ai_running

    solara.Title("Sudamble")
    solara.Style(PAGE_CSS)

    # Responsive layout:
    # - Desktop/tablet: game board on the left, statistics on the right.
    # - Phone: automatically stacks into one column so nothing gets squeezed.
    with solara.Div(
        style=(
            "width:100%; min-height:100vh; box-sizing:border-box; "
            "display:flex; justify-content:center; align-items:flex-start; "
            "margin:0; padding:20px 12px; overflow-x:hidden;"
        )
    ):
        with solara.Div(
            style=(
                "width:100%; max-width:1000px; box-sizing:border-box; "
                "display:flex; flex-wrap:wrap; align-items:flex-start; "
                "justify-content:center; gap:28px; margin:0 auto;"
            )
        ):
            # LEFT SIDE: title, controls, board and legend
            with solara.Div(
                style=(
                    "flex:1 1 560px; min-width:0; max-width:620px; "
                    "display:flex; flex-direction:column; align-items:center; "
                    "gap:14px; box-sizing:border-box;"
                )
            ):
                with solara.Column(
                    gap="0px",
                    style=(
                        "width:100%; display:flex; flex-direction:column; "
                        "align-items:center;"
                    ),
                ):
                    solara.Div(children=["Sudamble"], classes=["sudamble-title"])
                    solara.Div(
                        children=[
                            "Sudoku + Scramble: swap adjacent movable tiles inside the "
                            "same 3x3 box until there are zero conflicts."
                        ],
                        classes=["sudamble-sub"],
                    )

                # Controls
                with solara.Div(
                    style=(
                        "width:100%; display:flex; flex-direction:column; "
                        "align-items:center; gap:10px;"
                    )
                ):
                    # First row: Difficulty + AI Solver
                    with solara.Div(
                        style="display:flex; flex-wrap:wrap; justify-content:center; gap:12px;"
                    ):
                        solara.ToggleButtonsSingle(
                            value=session.level,
                            values=list(LEVELS),
                            on_value=on_level_change,
                        )
                        solara.Button(
                            "AI Solver",
                            icon_name="mdi-robot",
                            on_click=on_ai_solve,
                            color="success",
                            disabled=busy or model.completed,
                        )

                    # Second row: New Puzzle + Undo
                    with solara.Div(
                        style="display:flex; flex-wrap:wrap; justify-content:center; gap:12px;"
                    ):
                        solara.Button(
                            "New Puzzle",
                            icon_name="mdi-refresh",
                            on_click=on_new_puzzle,
                            color="primary",
                            disabled=busy,
                        )
                        solara.Button(
                            "Undo",
                            icon_name="mdi-undo",
                            on_click=on_undo,
                            color="warning",
                            disabled=busy or not session.manual_history,
                        )

                # Message / result
                if model.completed:
                    ResultPanel(model)
                else:
                    text, tone = session.message
                    MessageBar(text, tone)

                # Board
                # Immutable tuple changes after every swap, so the board component
                # receives genuinely new data and visibly redraws the swapped tiles.
                board_values = tuple(cell.value for cell in model.cells)
                Board(
                    board_values,
                    frozenset(model.fixed_indices),
                    tuple(model.legal_pairs),
                    session.selected,
                    on_tile_click,
                ).key(f"board-{board_values}")

                # Legend
                with solara.Div(
                    style=(
                        "display:flex; flex-wrap:wrap; gap:16px; "
                        "justify-content:center; width:100%;"
                    )
                ):
                    LegendDot(COLOR_FIXED[0], "Fixed")
                    LegendDot(COLOR_OK[0], "No conflicts")
                    LegendDot(COLOR_CONFLICT[0], "Conflict")
                    LegendDot(COLOR_SELECTED[0], "Selected")

            # RIGHT SIDE: statistics
            with solara.Div(
                style=(
                    "flex:0 1 300px; width:100%; max-width:320px; min-width:0; "
                    "display:flex; flex-direction:column; align-items:stretch; "
                    "gap:10px; box-sizing:border-box;"
                )
            ):
                solara.Div(
                    children=["Statistics"],
                    style=(
                        "font-size:1.25rem; font-weight:800; text-align:center; "
                        "margin-bottom:2px;"
                    ),
                )
                with solara.Div(
                    style=(
                        "display:flex; flex-direction:column; gap:10px; "
                        "width:100%;"
                    )
                ):
                    StatCard("Conflicts", model.conflicts)
                    StatCard("Manual moves", model.manual_steps)
                    StatCard("Path cost", model.path_cost)
                    StatCard("Pure A* steps", model.ai_reference_steps)


# Solara looks for a component called `Page` (or `app`).
# In a Jupyter notebook you can also simply run:  Page()
